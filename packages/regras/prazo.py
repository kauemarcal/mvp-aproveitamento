"""Regra dos 10 anos (R3), determinística. A data de hoje vem do relógio do backend."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/Sao_Paulo")
ANOS_LIMITE = 10


def hoje() -> date:
    return datetime.now(TZ).date()


def data_conclusao(ano: int, semestre: int | None = None) -> date:
    """Conclusão presumida no FIM do período (favorece o aluno: não envelhece a disciplina)."""
    if semestre == 1:
        return date(ano, 6, 30)
    return date(ano, 12, 31)


def mais_de_10_anos(ano: int, semestre: int | None = None, ref: date | None = None) -> dict:
    ref = ref or hoje()
    conc = data_conclusao(ano, semestre)
    try:
        limite = ref.replace(year=ref.year - ANOS_LIMITE)
    except ValueError:  # 29/02
        limite = ref.replace(year=ref.year - ANOS_LIMITE, day=28)
    anos = (ref - conc).days / 365.25
    return {"data_hoje": ref.isoformat(), "data_conclusao_considerada": conc.isoformat(),
            "anos_decorridos": round(anos, 2), "mais_de_10_anos": conc < limite}
