"""Regras determinísticas aplicadas antes e depois do agente."""
import re

from config.settings import Regras
from packages.dominio.modelos import DisciplinaOrigem, DisciplinaPPC


def nota_numerica(nota: str | None) -> float | None:
    if not nota:
        return None
    m = re.search(r"\d+(?:[.,]\d+)?", nota)
    return float(m.group().replace(",", ".")) if m else None


def avaliar_regras(origem: DisciplinaOrigem, ppc: DisciplinaPPC | None, r: Regras) -> dict:
    """Retorna quais regras foram atendidas/falharam (None = não avaliável)."""
    ch_ok = None
    if origem.carga_horaria is not None and ppc is not None:
        ch_ok = origem.carga_horaria >= ppc.carga_horaria * r.carga_horaria_minima_pct / 100
    n = nota_numerica(origem.nota_ou_conceito)
    nota_ok = None if n is None else n >= r.nota_minima
    return {
        "carga_horaria_ok": ch_ok,
        "nota_ok": nota_ok,
        "tem_ementa": bool(origem.ementa and origem.ementa.strip()),
        "confianca_extracao_ok": origem.confianca_extracao >= r.confianca_minima,
    }


def exige_analise(regras: dict) -> bool:
    """Sem ementa ou extração incerta: nunca sugerir aproveitamento."""
    return not regras["tem_ementa"] or not regras["confianca_extracao_ok"]


def avaliar_item(origens: list[DisciplinaOrigem], ch_ppc: int | None, ref=None) -> dict:
    """Fatos determinísticos de um item (uma ou mais origens): R1, R2 e R3."""
    from packages.regras import prazo
    sem_carga = any(o.carga_horaria is None for o in origens)
    soma = None if sem_carga else sum(o.carga_horaria for o in origens)
    antigas = [o.id for o in origens if o.ano_conclusao and
               prazo.mais_de_10_anos(o.ano_conclusao, o.semestre, ref)["mais_de_10_anos"]]
    return {"sem_carga_horaria": sem_carga, "carga_origem_total": soma,
            "carga_menor_que_ppc": (soma < ch_ppc) if (soma is not None and ch_ppc) else None,
            "mais_de_10_anos": bool(antigas), "origens_antigas": antigas,
            "sem_data_conclusao": any(o.ano_conclusao is None for o in origens),
            "tem_ementa": all(bool(o.ementa and o.ementa.strip()) for o in origens)}
