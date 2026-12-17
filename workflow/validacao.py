"""Validação de proposta e de citações (critério de aceite: citação inválida -> requer_analise)."""
import re

from config.settings import Regras
from packages.dominio.modelos import Chunk, ItemProposta

MAX_PALAVRAS_TRECHO = 25
# Decisão do agente (proibida: quem decide é o coordenador). "Status: aprovado" descreve o histórico do aluno e é permitido.
FRASES_DE_DECISAO = re.compile(
    r"\b(?:in)?deferid[oa]s?\b|\bfica(?:m)? (?:aprovad|aproveitad)|\b(?:aproveitamento|equival[eê]ncia|pedido) "
    r"(?:est[aá] |foi |fica )?(?:aprovad|concedid|homologad)|\b(?:eu )?aprovo\b|\bhomologo\b", re.I)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def citacao_valida(chunk_id: str, trecho: str, contexto: dict[str, Chunk]) -> bool:
    chunk = contexto.get(chunk_id)
    if chunk is None or not trecho.strip():
        return False
    if len(trecho.split()) > MAX_PALAVRAS_TRECHO:
        return False
    # reticências ("[...]", "...", "…") separam fragmentos; cada fragmento deve ser literal no chunk
    fragmentos = [f for f in re.split(r"\[\s*\.\.\.\s*\]|\.{3}|…", trecho) if f.strip(" .;,\n")]
    return bool(fragmentos) and all(_norm(f).strip(" .;,") in _norm(chunk.conteudo) for f in fragmentos)


def rebaixar(item: ItemProposta, motivo: str) -> ItemProposta:
    return item.model_copy(update={
        "status": "requer_analise", "grupo": "C", "regra_aplicada": item.regra_aplicada or "validacao_backend",
        "justificativa": f"[Rebaixado automaticamente: {motivo}] {item.justificativa}",
    })


def validar_proposta(item: ItemProposta, contexto: dict[str, Chunk], regras: Regras,
                     regras_det: dict | None = None) -> ItemProposta:
    """Aplica validações; devolve o item, possivelmente rebaixado a requer_analise."""
    if item.status == "requer_analise":
        return item
    if not item.citacoes:
        return rebaixar(item, "sem citação do PPC")
    for c in item.citacoes:
        if not citacao_valida(c.chunk_id, c.trecho, contexto):
            return rebaixar(item, f"citação inválida ({c.chunk_id})")
    if FRASES_DE_DECISAO.search(item.justificativa):
        return rebaixar(item, "justificativa com frase de decisão")
    if item.confianca < regras.confianca_minima:
        return rebaixar(item, "confiança baixa")
    if regras_det and item.status == "aproveitavel":
        if regras_det.get("carga_horaria_ok") is False:
            return item.model_copy(update={"status": "com_complementacao"})
        if regras_det.get("nota_ok") is False:
            return rebaixar(item, "nota abaixo do mínimo")
    return item
