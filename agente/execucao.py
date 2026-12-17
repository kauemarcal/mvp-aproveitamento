"""Execução de um agente do Foundry (API de agentes v2: Responses + conversations).

Equivale a threads/runs/requires_action do esboço do doc: cada conversa é a "thread" do caso e cada
function_call do agente é respondida pelo backend com function_call_output.
"""
import json
import logging
import time
from dataclasses import dataclass, field

from agente.funcoes import FuncoesCaso
from workflow.progresso import registrar


@dataclass
class ResultadoExecucao:
    texto: str
    conversa_id: str
    response_ids: list[str] = field(default_factory=list)


def _resumo(nome: str, args: dict, saida: dict) -> tuple[str, str | None]:
    """(mensagem segura para log, detalhe só para a tela)."""
    if nome == "buscar_ppc":
        return f"ferramenta buscar_ppc -> {len(saida.get('resultados', []))} trechos", f"consulta: {args.get('consulta', '')[:120]}"
    if nome == "registrar_proposta":
        return ("ferramenta registrar_proposta -> " + ("ok" if saida.get("ok") else "ERRO: " + str(saida.get("erro"))[:120]),
                f"grupo {args.get('grupo')} | origens {args.get('ids_origem')}")
    if nome == "registrar_propostas":
        return (f"ferramenta registrar_propostas -> {saida.get('registradas', 0)} propostas"
                + ("" if saida.get("ok") else f" (ERROS: {str(saida.get('erros'))[:160]})"), None)
    if nome == "registrar_disciplinas":
        return f"ferramenta registrar_disciplinas -> {saida.get('total', 0)} disciplinas", None
    return f"ferramenta {nome}", None


class LimiteDeUso(Exception):
    """Cota de tokens/min do deployment excedida (rate_limit_exceeded)."""


ESPERAS_LIMITE_S = (20, 40, 60, 60, 60)  # esperas progressivas antes de desistir da rodada
ESPERA_MAX_S = 420       # teto por chamada ao modelo (7 min; uma rodada normal leva até ~2 min)
INTERVALO_S = 3
FALHAS_CONSULTA_MAX = 8  # erros de rede seguidos ao consultar o mesmo id antes de desistir


def _criar(oc, agente: str, **kw):
    """Chamada ao modelo em SEGUNDO PLANO: o POST devolve um id na hora (status queued) e o resultado é consultado
    (polling) até concluir. Sem conexão longa aberta: o gateway derrubava requisições sem resposta após ~2 min
    (medido: 121 s). Se a rede falhar durante a consulta, só consulta de novo o mesmo id (idempotente)."""
    r = oc.responses.create(background=True, **kw)
    if not hasattr(r, "status") or r.status == "completed":  # cliente síncrono (testes) ou já concluída
        return r
    t0 = ultimo = time.time()
    falhas = 0
    while r.status in ("queued", "in_progress"):
        if time.time() - t0 > ESPERA_MAX_S:
            raise TimeoutError(f"modelo não concluiu em {ESPERA_MAX_S}s (id {r.id}, status {r.status})")
        time.sleep(INTERVALO_S)
        try:
            r = oc.responses.retrieve(r.id)
            falhas = 0
        except Exception as e:  # noqa: BLE001
            if not _transitorio(e) or (falhas := falhas + 1) > FALHAS_CONSULTA_MAX:
                raise
            registrar(f"[{agente}] falha ao consultar o modelo ({type(e).__name__}); consultando de novo", nivel=logging.WARNING)
        if time.time() - ultimo >= 15:
            ultimo = time.time()
            registrar(f"[{agente}] modelo processando... {time.time() - t0:.0f}s ({r.status})")
    if r.status != "completed":
        err = getattr(r, "error", None)
        if "rate_limit" in str(getattr(err, "code", "")) + str(err):
            raise LimiteDeUso(str(getattr(err, "message", err)))
        raise RuntimeError(f"resposta do modelo terminou como {r.status}: {getattr(r, 'error', None) or getattr(r, 'incomplete_details', None)}")
    return r


def _criar_com_espera(oc, agente: str, **kw):
    """Se a cota de tokens estourar, espera e repete só esta rodada (a conversa continua válida)."""
    for n, espera in enumerate((*ESPERAS_LIMITE_S, None)):
        try:
            return _criar(oc, agente, **kw)
        except LimiteDeUso as e:
            if espera is None:
                raise
            registrar(f"[{agente}] limite de tokens/min do modelo atingido; aguardando {espera}s e repetindo a rodada "
                      f"({n + 1}/{len(ESPERAS_LIMITE_S)})", nivel=logging.WARNING)
            time.sleep(espera)


def _tokens(r) -> str:
    u = getattr(r, "usage", None)
    if not u:
        return ""
    raz = getattr(getattr(u, "output_tokens_details", None), "reasoning_tokens", None)
    return f" [tokens: {u.input_tokens} entrada, {u.output_tokens} saída" + (f" ({raz} de raciocínio)" if raz else "") + "]"


def _transitorio(e: Exception) -> bool:
    """Erros que justificam repetir a execução inteira em uma conversa nova."""
    import openai
    if isinstance(e, LimiteDeUso):
        return True
    if isinstance(e, (openai.APIConnectionError, openai.APITimeoutError, openai.InternalServerError, openai.RateLimitError,
                      ConnectionError, TimeoutError)):
        return True
    if type(e).__module__.split(".")[0] in {"httpx", "httpx2", "httpcore", "httpcore2"}:  # erro de transporte no stream
        return True
    # conversa com chamada de função sem resposta (requisição duplicada/perdida)
    return isinstance(e, openai.BadRequestError) and "No tool output found" in str(e)


def executar_agente(oc, agente: str, entrada: str, funcoes: FuncoesCaso, max_rodadas: int | None = None,
                    tentativas: int = 3) -> ResultadoExecucao:
    """Executa o agente. Sem reenvio automático do cliente (ele duplicaria mensagens numa conversa já usada):
    em erro transitório, descarta a conversa e recomeça do zero com o estado das funções limpo."""
    if hasattr(oc, "with_options"):
        oc = oc.with_options(max_retries=0, timeout=900)
    for n in range(1, tentativas + 1):
        try:
            return _executar(oc, agente, entrada, funcoes, max_rodadas)
        except Exception as e:  # noqa: BLE001
            if n == tentativas or not _transitorio(e):
                raise
            espera = 5 * n
            registrar(f"[{agente}] falha transitória ({type(e).__name__}); nova conversa em {espera}s (tentativa {n + 1}/{tentativas})",
                      nivel=logging.WARNING)
            funcoes.reiniciar()
            time.sleep(espera)


def _executar(oc, agente: str, entrada: str, funcoes: FuncoesCaso, max_rodadas: int | None = None) -> ResultadoExecucao:
    from config.settings import settings
    max_rodadas = max_rodadas or settings.agente_max_rodadas
    extra = {"agent_reference": {"name": agente, "type": "agent_reference"}}
    registrar(f"[{agente}] enviando entrada ao modelo ({len(entrada)} caracteres)...")
    t = time.time()
    conv = oc.conversations.create()
    resp = _criar_com_espera(oc, agente, conversation=conv.id, input=entrada, extra_body=extra)
    ids = [resp.id]
    registrar(f"[{agente}] rodada 1: modelo respondeu em {time.time() - t:.0f}s{_tokens(resp)}")
    for rodada in range(2, max_rodadas + 2):
        chamadas = [o for o in resp.output if o.type == "function_call"]
        if not chamadas:
            registrar(f"[{agente}] terminou ({rodada - 1} rodadas)")
            return ResultadoExecucao(resp.output_text or "", conv.id, ids)
        saidas = []
        for c in chamadas:
            args = json.loads(c.arguments or "{}")
            saida = funcoes.chamar(c.name, args)
            msg, det = _resumo(c.name, args, saida)
            registrar(msg, det)
            saidas.append({"type": "function_call_output", "call_id": c.call_id,
                           "output": json.dumps(saida, ensure_ascii=False)})
        t = time.time()
        resp = _criar_com_espera(oc, agente, conversation=conv.id, input=saidas, extra_body=extra)
        ids.append(resp.id)
        registrar(f"[{agente}] rodada {rodada}: modelo respondeu em {time.time() - t:.0f}s{_tokens(resp)}")
    raise RuntimeError(f"agente {agente} excedeu {max_rodadas} rodadas")
