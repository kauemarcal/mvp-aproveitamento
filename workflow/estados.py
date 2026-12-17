from enum import StrEnum


class Estado(StrEnum):
    INTAKE = "INTAKE"
    EXTRAINDO = "EXTRAINDO"
    COMPARANDO = "COMPARANDO"
    AGUARDANDO_REVISAO = "AGUARDANDO_REVISAO"
    RELATORIO = "RELATORIO"
    CONCLUIDO = "CONCLUIDO"
    FALHA = "FALHA"


TRANSICOES: dict[Estado, set[Estado]] = {
    Estado.INTAKE: {Estado.EXTRAINDO, Estado.FALHA},
    Estado.EXTRAINDO: {Estado.COMPARANDO, Estado.FALHA},
    Estado.COMPARANDO: {Estado.AGUARDANDO_REVISAO, Estado.FALHA},
    Estado.AGUARDANDO_REVISAO: {Estado.RELATORIO},
    Estado.RELATORIO: {Estado.CONCLUIDO, Estado.FALHA},
    Estado.CONCLUIDO: set(),
    Estado.FALHA: set(),
}


class TransicaoInvalida(Exception):
    pass


def validar_transicao(origem: Estado, destino: Estado) -> None:
    if destino not in TRANSICOES[origem]:
        raise TransicaoInvalida(f"{origem} -> {destino} não permitida")
