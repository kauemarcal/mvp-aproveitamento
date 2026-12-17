"""Funções chamadas pelos agentes. Executam no backend; o agente só sugere."""
from collections.abc import Callable
from datetime import date

import re
import unicodedata

from pydantic import ValidationError

from packages.dominio.modelos import Chunk, DisciplinaOrigem, ItemProposta
from packages.regras import prazo

TOOLS_EXTRATOR = [{
    "name": "listar_disciplinas",
    "description": "Somente no modo 'listar': registra os rótulos das disciplinas cursadas, uma por tentativa cursada, na ordem do documento.",
    "parameters": {"type": "object", "properties": {"rotulos": {"type": "array", "items": {"type": "string"},
        "description": "ex.: 'Didática Geral - 2024/1' (nome e período; só o nome se não houver período)"}}, "required": ["rotulos"]},
}, {
    "name": "registrar_disciplinas",
    "description": "Registra a lista completa de disciplinas extraídas dos documentos. Chamar uma única vez.",
    "parameters": {"type": "object", "properties": {
        "ies_origem": {"type": ["string", "null"], "description": "instituição de origem do aluno"},
        "ingresso_origem": {"type": ["string", "null"], "description": "ano/semestre de ingresso na origem, ex. 2011/2"},
        "disciplinas": {"type": "array", "items": {
        "type": "object", "properties": {
            "nome": {"type": "string"}, "codigo": {"type": ["string", "null"]},
            "carga_horaria": {"type": ["integer", "null"]},
            "nota_ou_conceito": {"type": ["string", "null"]},
            "situacao": {"type": ["string", "null"]},
            "ano_conclusao": {"type": ["integer", "null"]}, "semestre": {"type": ["integer", "null"]},
            "ementa_inicio": {"type": ["string", "null"], "description": "primeiras 6 a 10 palavras do conteúdo programático/ementa da disciplina, copiadas literalmente do documento"},
            "ementa_fim": {"type": ["string", "null"], "description": "últimas 6 a 10 palavras do mesmo conteúdo, copiadas literalmente"},
            "instituicao": {"type": ["string", "null"]},
            "documento_origem": {"type": ["string", "null"]},
            "legenda_conceitos": {"type": ["string", "null"]},
            "confianca_extracao": {"type": "number"}},
        "required": ["nome"]}}}, "required": ["disciplinas"]},
}]

TOOLS_COMPARADOR = [
    {"name": "obter_data_atual",
     "description": "Retorna a data de hoje (fonte oficial do sistema). Use sempre que precisar da data.",
     "parameters": {"type": "object", "properties": {}}},
    {"name": "verificar_prazo_10_anos",
     "description": "Informa se uma disciplina concluída no ano/semestre dado tem mais de 10 anos em relação a hoje (R3).",
     "parameters": {"type": "object", "properties": {
         "ano_conclusao": {"type": "integer"}, "semestre": {"type": ["integer", "null"], "description": "1 ou 2, se conhecido"}},
         "required": ["ano_conclusao"]}},
    {"name": "buscar_ppc",
     "description": "Busca trechos do PPC do curso do caso (versão e curso fixados pelo sistema).",
     "parameters": {"type": "object", "properties": {
         "consulta": {"type": "string"},
         "tipo": {"type": ["string", "null"], "enum": ["disciplina", "regra_aproveitamento", "matriz", "geral", None]}},
         "required": ["consulta"]}},
    {"name": "registrar_propostas",
     "description": "Registra, numa única chamada, as recomendações de todas as disciplinas Mackenzie analisadas (e das origens sem correspondência).",
     "parameters": {"type": "object", "properties": {"propostas": {"type": "array", "items": {"type": "object", "properties": {
         "ids_origem": {"type": "array", "items": {"type": "string"}, "description": "ids das disciplinas de origem usadas"},
         "disciplina_ppc_codigo": {"type": ["string", "null"]},
         "disciplina_ppc_nome": {"type": ["string", "null"], "description": "nome da disciplina Mackenzie na matriz vigente"},
         "conteudo_programatico_origem": {"type": "string", "description": "resumo (1 a 3 frases) do conteúdo programático da(s) origem(ns)"},
         "comparacao_ppc": {"type": "string", "description": "comparação com a ementa do PPC: o que coincide, o que falta, objetivos e carga horária (2 a 4 frases)"},
         "ch_ppc": {"type": ["integer", "null"], "description": "carga horária da disciplina Mackenzie em HORAS-RELÓGIO (h/r)"},
         "grupo": {"type": "string", "enum": ["A", "B", "C"]},
         "regra_aplicada": {"type": ["string", "null"]},
         "percentual_equivalencia": {"type": ["number", "null"]},
         "confianca": {"type": "number"}, "justificativa": {"type": "string"},
         "citacoes": {"type": "array", "items": {"type": "object", "properties": {
             "chunk_id": {"type": "string"}, "trecho": {"type": "string"}}, "required": ["chunk_id", "trecho"]}}},
         "required": ["ids_origem", "grupo", "confianca", "justificativa", "conteudo_programatico_origem", "comparacao_ppc"]}}}, "required": ["propostas"]}},
    {"name": "registrar_matriz",
     "description": "Registra a matriz curricular vigente do curso usada na análise e suas cargas horárias totais. Chamar uma vez, depois de consultar o PPC.",
     "parameters": {"type": "object", "properties": {
         "descricao": {"type": "string", "description": "ex.: Matriz vigente do PPC 2025, Letras Licenciatura"},
         "cargas_totais": {"type": "array", "items": {"type": "object", "properties": {
             "modalidade": {"type": "string", "description": "presencial, semipresencial ou única"},
             "horas": {"type": "number", "description": "carga horária total da matriz em horas-relógio"}},
             "required": ["modalidade", "horas"]}},
         "fonte": {"type": ["string", "null"], "description": "chunk_id ou documento do PPC de onde vieram os dados"},
         "observacoes": {"type": ["string", "null"]}},
         "required": ["descricao", "cargas_totais"]}},
]

def _norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def _compativeis(a: DisciplinaOrigem, b: DisciplinaOrigem) -> bool:
    """Mesma disciplina cursada na mesma ocasião: campos presentes nos dois lados devem coincidir."""
    if _norm(a.nome) != _norm(b.nome):
        return False
    for campo in ("ano_conclusao", "semestre", "carga_horaria"):
        x, y = getattr(a, campo), getattr(b, campo)
        if x is not None and y is not None and x != y:
            return False
    for campo in ("situacao", "nota_ou_conceito"):
        x, y = _norm(getattr(a, campo)), _norm(getattr(b, campo))
        if x and y and x != y:
            return False
    return True


def juntar_duplicadas(discs: list[DisciplinaOrigem]) -> list[DisciplinaOrigem]:
    """Une entradas da mesma disciplina (ex.: linha do histórico + trecho de ementas). Preserva tentativas distintas
    (reprovada e depois aprovada, períodos diferentes)."""
    out: list[DisciplinaOrigem] = []
    for d in discs:
        alvo = next((o for o in out if _compativeis(o, d)), None)
        if alvo is None:
            out.append(d.model_copy())
            continue
        for campo, v in d.model_dump().items():
            atual = getattr(alvo, campo)
            if campo == "id":
                continue
            if campo == "confianca_extracao":
                alvo.confianca_extracao = min(alvo.confianca_extracao, v)
            elif campo == "ementa":
                if v and len(v) > len(atual or ""):
                    alvo.ementa = v
            elif atual in (None, "") and v not in (None, ""):
                setattr(alvo, campo, v)
    return out


MAX_EMENTA = 6000


def _padrao_palavras(trecho: str) -> re.Pattern | None:
    palavras = re.findall(r"\S+", trecho or "")
    return re.compile(r"\s+".join(re.escape(p) for p in palavras), re.I) if palavras else None


def recortar_ementa(textos: dict[str, str], inicio: str | None, fim: str | None, documento: str | None = None) -> str | None:
    """Texto entre as âncoras literais (tolerante a espaços/quebras e caixa). Sem fim: até MAX_EMENTA caracteres."""
    pi = _padrao_palavras(inicio or "")
    if not pi:
        return None
    nomes = [n for n in textos if documento and n in documento] or list(textos)
    for n in nomes:
        t = textos[n]
        m = pi.search(t)
        if not m:
            continue
        pf = _padrao_palavras(fim or "")
        mf = pf.search(t, m.end() - 1) if pf else None
        fim_idx = mf.end() if mf else min(len(t), m.start() + MAX_EMENTA // 2)
        return t[m.start(): min(fim_idx, m.start() + MAX_EMENTA)].strip()
    return None


Busca = Callable[[str, str | None], list[Chunk]]


class FuncoesCaso:
    def __init__(self, busca: Busca | None = None, hoje: Callable[[], date] = prazo.hoje):
        self.busca, self._hoje = busca, hoje
        self.disciplinas: list[DisciplinaOrigem] | None = None
        self.propostas: list[ItemProposta] = []
        self.contexto: dict[str, Chunk] = {}
        self.chamadas: list[str] = []
        self.matriz: dict = {}
        self.identificacao: dict = {}
        self.rotulos: list[str] | None = None
        self.textos: dict[str, str] = {}   # texto dos documentos (para recortar ementas)

    def reiniciar(self):
        """Descarta o que uma execução abandonada registrou (nova tentativa começa limpa)."""
        self.disciplinas, self.propostas, self.contexto, self.chamadas = None, [], {}, []
        self.matriz, self.identificacao, self.rotulos = {}, {}, None

    def chamar(self, nome: str, args: dict) -> dict:
        self.chamadas.append(nome)
        fn = getattr(self, f"_{nome}", None)
        if fn is None:
            return {"erro": f"função desconhecida: {nome}"}
        try:
            return fn(**args)
        except (ValidationError, TypeError, ValueError) as e:
            return {"erro": f"argumentos inválidos: {str(e)[:300]}"}

    def _obter_data_atual(self) -> dict:
        d = self._hoje()
        return {"data": d.isoformat(), "ano": d.year, "mes": d.month, "dia": d.day}

    def _verificar_prazo_10_anos(self, ano_conclusao: int, semestre: int | None = None) -> dict:
        return prazo.mais_de_10_anos(ano_conclusao, semestre, self._hoje())

    def _buscar_ppc(self, consulta: str, tipo: str | None = None) -> dict:
        if self.busca is None:
            return {"erro": "base do PPC indisponível"}
        chunks = self.busca(consulta, tipo)
        self.contexto.update({c.chunk_id: c for c in chunks})
        return {"resultados": [c.model_dump(exclude_none=True) for c in chunks]}

    def _registrar_proposta(self, ids_origem: list[str], grupo: str, confianca: float, justificativa: str,
                            citacoes: list[dict] | None = None, disciplina_ppc_codigo: str | None = None,
                            ch_ppc: int | None = None, regra_aplicada: str | None = None,
                            percentual_equivalencia: float | None = None, disciplina_ppc_nome: str | None = None,
                            conteudo_programatico_origem: str | None = None,
                            comparacao_ppc: str | None = None) -> dict:
        if not ids_origem:
            return {"erro": "ids_origem vazio"}
        item = ItemProposta(
            disciplina_origem_id=ids_origem[0], ids_origem=ids_origem, grupo=grupo, status="requer_analise",
            confianca=min(max(confianca, 0), 1), justificativa=justificativa, citacoes=citacoes or [],
            disciplina_ppc_codigo=disciplina_ppc_codigo, ch_ppc=ch_ppc, regra_aplicada=regra_aplicada,
            percentual_equivalencia=percentual_equivalencia, disciplina_ppc_nome=disciplina_ppc_nome,
            conteudo_programatico_origem=conteudo_programatico_origem, comparacao_ppc=comparacao_ppc)
        self.propostas.append(item)  # status final é definido pelo backend (workflow)
        return {"ok": True, "registradas": len(self.propostas)}

    def _registrar_propostas(self, propostas: list[dict]) -> dict:
        erros = []
        for n, p in enumerate(propostas):
            try:
                r = self._registrar_proposta(**p)
            except (ValidationError, TypeError, ValueError) as e:
                r = {"erro": str(e)[:200]}
            if "erro" in r:
                erros.append({"indice": n, "erro": r["erro"]})
        return {"ok": not erros, "registradas": len(self.propostas), "erros": erros}

    def _registrar_matriz(self, descricao: str, cargas_totais: list[dict], fonte: str | None = None,
                          observacoes: str | None = None) -> dict:
        self.matriz = {"descricao": descricao, "cargas_totais": cargas_totais, "fonte": fonte, "observacoes": observacoes}
        return {"ok": True}

    def _listar_disciplinas(self, rotulos: list[str]) -> dict:
        self.rotulos = [r.strip() for r in rotulos if r and r.strip()]
        return {"ok": True, "total": len(self.rotulos)}

    def _resolver_ementa(self, d: dict) -> str | None:
        """Recorta a ementa do texto original a partir das âncoras (início/fim) dadas pelo extrator."""
        ini, fim = d.pop("ementa_inicio", None), d.pop("ementa_fim", None)
        if d.get("ementa"):
            return d["ementa"]
        return recortar_ementa(self.textos, ini, fim, d.get("documento_origem"))

    def _registrar_disciplinas(self, disciplinas: list[dict], ies_origem: str | None = None,
                               ingresso_origem: str | None = None) -> dict:
        self.identificacao = {"ies_origem": ies_origem, "ingresso_origem": ingresso_origem}
        out = []
        for i, d in enumerate(disciplinas):
            d = {k: v for k, v in d.items() if v is not None}
            em = self._resolver_ementa(d)
            if em:
                d["ementa"] = em
            d.setdefault("confianca_extracao", 0.5)
            out.append(DisciplinaOrigem(id=f"d{i + 1}", **d))
        unicas = juntar_duplicadas(out)
        for i, d in enumerate(unicas):  # ids sequenciais após a junção
            d.id = f"d{i + 1}"
        self.disciplinas = unicas
        return {"ok": True, "total": len(unicas), "juntadas": len(out) - len(unicas)}
