"""Teste real contra o Foundry, com PPC em memória (substitui o AI Search até a fase 5)."""
from datetime import date
from packages.dominio.modelos import Chunk, ContextoCaso
from workflow.foundry import ComparadorFoundry, ExtratorFoundry

PPC = [
 Chunk(chunk_id="ppc-alg1", tipo="disciplina", ppc_versao="2026-r1", codigo="ALG1", nome="Algoritmos", periodo=None,
       conteudo="ALG1 Algoritmos, 60 horas. Ementa: estruturas de controle, vetores, funções e recursividade."),
 Chunk(chunk_id="ppc-calc1", tipo="disciplina", ppc_versao="2026-r1", codigo="CALC1", nome="Cálculo I",
       conteudo="CALC1 Cálculo I, 80 horas. Ementa: limites, derivadas e integrais de uma variável."),
 Chunk(chunk_id="ppc-matriz", tipo="matriz", ppc_versao="2026-r1",
       conteudo="Carga horária total da matriz: 3000 horas. ALG1 60h; CALC1 80h."),
 Chunk(chunk_id="ppc-regra", tipo="regra_aplicaçao" if False else "regra_aproveitamento", ppc_versao="2026-r1",
       conteudo="Limite de aproveitamento: 2/3 da carga horária total da matriz."),
]
def busca(consulta, tipo):
    return [c for c in PPC if tipo in (None, c.tipo)] if tipo else PPC

HIST = """UNIVERSIDADE EXEMPLO - HISTÓRICO ESCOLAR - Aluno: Ana Teste
Algoritmos e Programação | cód AP01 | 72h | Nota 8,5 | Aprovado | 2024/1
Cálculo Diferencial | cód CD01 | 80h | Nota 7,0 | Aprovado | 2012/2
Física I | cód F01 | sem carga horária | Aprovado | 2023/2
EMENTAS
Algoritmos e Programação: estruturas de controle, vetores, funções, recursividade.
Cálculo Diferencial: limites, derivadas e integrais de uma variável.
"""
discs = ExtratorFoundry().extrair({"historico.txt": HIST})
for d in discs: print("EXT", d.id, d.nome, d.carga_horaria, d.ano_conclusao, d.situacao, round(d.confianca_extracao, 2))
cmp = ComparadorFoundry(lambda v, c: busca, hoje=lambda: date(2026, 12, 15))
r = cmp.comparar(ContextoCaso(caso_id="x", nome="Ana Teste", ra_mascarado="***1234", curso="Sistemas de Informação",
                              ppc_versao="2026-r1", disciplinas=discs))
for i in r.itens: print("PROP", i.ids_origem, i.disciplina_ppc_codigo, i.grupo, i.regra_aplicada, i.percentual_equivalencia, [c.chunk_id for c in i.citacoes])
print("chunks recuperados:", list(r.contexto)); print("execuções:", len(r.execucao_ids)); print(r.analise[-700:])
