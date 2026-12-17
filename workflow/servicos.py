"""Interfaces dos serviços externos + implementações fake (modo local, sem Azure)."""
from typing import Protocol

from packages.dominio.modelos import Chunk, ContextoCaso, DisciplinaOrigem, ItemProposta, ResultadoComparacao


class LeitorDocumentos(Protocol):
    def ler(self, nome: str, conteudo: bytes) -> str: ...


class Extrator(Protocol):
    def extrair(self, textos: dict[str, str]) -> list[DisciplinaOrigem]: ...


class Comparador(Protocol):
    def comparar(self, ctx: ContextoCaso) -> ResultadoComparacao: ...


class LeitorFake:
    def ler(self, nome: str, conteudo: bytes) -> str:
        return conteudo.decode("utf-8", errors="ignore")


class ExtratorFake:
    """Formato de linha: nome;codigo;carga;nota;ementa;ano  (somente para dev/testes)."""
    def extrair(self, textos: dict[str, str]) -> list[DisciplinaOrigem]:
        out = []
        for arq, txt in textos.items():
            for i, linha in enumerate(l for l in txt.splitlines() if l.strip()):
                p = [x.strip() for x in linha.split(";")] + [""] * 6
                out.append(DisciplinaOrigem(
                    id=f"{arq}-{i}", nome=p[0], codigo=p[1] or None,
                    carga_horaria=int(p[2]) if p[2].isdigit() else None,
                    nota_ou_conceito=p[3] or None, ementa=p[4] or None,
                    ano_conclusao=int(p[5]) if p[5].isdigit() else None,
                    documento_origem=arq, confianca_extracao=1.0, situacao="Aprovado"))
        return out


class ComparadorFake:
    def __init__(self, base: list[Chunk]):
        self.base = base

    def comparar(self, ctx: ContextoCaso) -> ResultadoComparacao:
        itens, usados = [], {}
        for d in ctx.disciplinas:
            ch = [c for c in self.base if c.ppc_versao == ctx.ppc_versao and c.tipo == "disciplina"
                  and c.nome and c.nome.lower() == d.nome.lower()]
            if not ch:
                itens.append(ItemProposta(disciplina_origem_id=d.id, ids_origem=[d.id], grupo="C", confianca=0.3,
                                          status="requer_analise", justificativa="Nenhuma disciplina correspondente recuperada."))
                continue
            c = ch[0]
            usados[c.chunk_id] = c
            itens.append(ItemProposta(
                disciplina_origem_id=d.id, ids_origem=[d.id], disciplina_ppc_codigo=c.codigo, disciplina_ppc_nome=c.nome, grupo="A",
                conteudo_programatico_origem=(d.ementa or "")[:200], comparacao_ppc="Nome e ementa correspondem à disciplina do PPC.",
                status="requer_analise", confianca=0.9, justificativa=f"Nome e ementa correspondem a {c.nome}.",
                citacoes=[{"chunk_id": c.chunk_id, "trecho": " ".join(c.conteudo.split()[:10])}]))
        return ResultadoComparacao(itens=itens, contexto=usados)
