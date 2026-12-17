"""Fluxo real: Extrator (Foundry) + Comparador (Foundry) + PPC real no AI Search (Pedagogia, 2026-1)."""
import time
from config.settings import settings
from conhecimento.busca import fabrica_busca
from packages.dominio.modelos import ContextoCaso
from workflow.foundry import ComparadorFoundry, ExtratorFoundry

b = fabrica_busca(settings.ppc_versao_ativa, "Pedagogia")
for c in b("Didática planejamento e avaliação do ensino", "disciplina")[:3]:
    print("BUSCA", c.tipo, c.nome, c.codigo, c.chunk_id)
print("filtro errado ->", len(fabrica_busca("9999", "Pedagogia")("Didática", None)), "resultados")

HIST = """FACULDADE EXEMPLO - HISTÓRICO ESCOLAR - Curso de Licenciatura em Pedagogia - Aluna: Ana Teste
Didática Geral | 80 horas | Nota 8,0 | Aprovado | 2024/1
Sociologia da Educação | 60 horas | Nota 7,5 | Aprovado | 2013/2
Psicologia da Educação | sem carga horária | Aprovado | 2023/2
Filosofia | 40 horas | Nota 9,0 | Reprovado | 2024/2
EMENTAS
Didática Geral: conceito de didática, planejamento e avaliação do ensino e da aprendizagem, currículo e práticas interdisciplinares, gestão da sala de aula, planos de aula e de ensino, BNCC.
Sociologia da Educação: sociologia e educação, desigualdade, escola e sociedade, cultura escolar.
Psicologia da Educação: teorias do desenvolvimento e da aprendizagem.
Filosofia: introdução ao pensamento filosófico.
"""
t0 = time.time()
discs = ExtratorFoundry().extrair({"historico.txt": HIST})
for d in discs: print("EXT", d.id, d.nome, d.carga_horaria, d.ano_conclusao, d.situacao)
r = ComparadorFoundry(fabrica_busca).comparar(ContextoCaso(
    caso_id="x", nome="Ana Teste", ra_mascarado="***1234", curso="Pedagogia", ppc_versao=settings.ppc_versao_ativa, disciplinas=discs))
for i in r.itens:
    print("PROP", i.ids_origem, i.disciplina_ppc_codigo, i.grupo, i.regra_aplicada, i.percentual_equivalencia, i.ch_ppc, [c.chunk_id[:8] for c in i.citacoes])
    print("   ", i.justificativa[:200].replace("\n", " "))
print("chunks recuperados:", len(r.contexto), "| tempo:", round(time.time() - t0), "s")
print(r.analise[:1500])
