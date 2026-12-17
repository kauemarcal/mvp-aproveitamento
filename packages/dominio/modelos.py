from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

Status = Literal["aproveitavel", "com_complementacao", "nao_aproveitavel", "requer_analise"]


class DisciplinaOrigem(BaseModel):
    id: str
    nome: str
    codigo: str | None = None
    carga_horaria: int | None = None
    nota_ou_conceito: str | None = None
    ementa: str | None = None
    instituicao: str = ""
    documento_origem: str = ""
    confianca_extracao: float = 1.0
    situacao: str | None = None          # aprovado, reprovado, cursando... (como no documento)
    ano_conclusao: int | None = None
    semestre: int | None = None
    legenda_conceitos: str | None = None


class DisciplinaPPC(BaseModel):
    codigo: str
    nome: str
    carga_horaria: int
    periodo: int | None = None
    ementa: str
    ppc_versao: str
    pagina: int


class Chunk(BaseModel):
    chunk_id: str
    conteudo: str
    tipo: Literal["disciplina", "regra_aproveitamento", "matriz", "geral"]
    ppc_versao: str
    codigo: str | None = None
    nome: str | None = None
    secao: str | None = None
    pagina: int | None = None
    ch_h_relogio: float | None = None
    ch_h_aula: float | None = None


class Citacao(BaseModel):
    chunk_id: str
    trecho: str  # no máximo 25 palavras, copiadas do contexto


Grupo = Literal["A", "B", "C"]
GRUPO_PARA_STATUS: dict[str, str] = {"A": "aproveitavel", "B": "nao_aproveitavel", "C": "requer_analise"}


class ItemProposta(BaseModel):
    disciplina_origem_id: str            # id do item (disciplina de origem principal)
    ids_origem: list[str] = []           # todas as origens, em combinações (inclui a principal)
    grupo: Grupo | None = None           # A recomendada, B não recomendada, C avaliação necessária
    regra_aplicada: str | None = None
    percentual_equivalencia: float | None = None
    ch_ppc: int | None = None
    disciplina_ppc_codigo: str | None = None
    disciplina_ppc_nome: str | None = None
    conteudo_programatico_origem: str | None = None   # resumo do conteúdo programático de origem
    comparacao_ppc: str | None = None                  # comparação com o PPC (coincidentes e ausentes)
    status: Status
    confianca: float = Field(ge=0, le=1)
    justificativa: str
    citacoes: list[Citacao] = []


class Decisao(BaseModel):
    item_id: str
    acao: Literal["aceitar", "alterar", "rejeitar"]
    status_final: str
    justificativa: str | None = None
    decidido_por: str
    decidido_em: datetime


class ContextoCaso(BaseModel):
    caso_id: str
    nome: str
    ra_mascarado: str
    curso: str
    ppc_versao: str
    disciplinas: list[DisciplinaOrigem]


class ResultadoComparacao(BaseModel):
    itens: list[ItemProposta]
    contexto: dict[str, Chunk]   # chunks efetivamente recuperados (base da validação de citações)
    analise: str = ""            # texto livre do agente (não é a saída principal)
    matriz: dict = {}            # matriz vigente: descricao, cargas_totais [{modalidade, horas}], fonte, observacoes
    execucao_ids: list[str] = []
