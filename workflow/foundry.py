"""Implementações dos serviços de linguagem sobre o Foundry Agent Service."""
import contextvars
import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor

from agente.execucao import executar_agente
from agente.funcoes import Busca, FuncoesCaso, juntar_duplicadas
from config.settings import settings
from packages.dominio.modelos import ContextoCaso, DisciplinaOrigem, ResultadoComparacao
from packages.llm.foundry import cliente_openai
from workflow.progresso import registrar

TOP_POR_DISCIPLINA = 3


class ExtratorFoundry:
    def __init__(self, oc=None, agente: str | None = None):
        self.oc, self.agente = oc, agente or settings.agente_extrator_nome
        self.identificacao: dict = {}

    def extrair(self, textos: dict[str, str]) -> list[DisciplinaOrigem]:
        docs = "\n\n".join(f"=== DOCUMENTO: {n} ===\n{t}" for n, t in textos.items())
        oc = self.oc or cliente_openai()
        n_blocos = settings.extrator_blocos
        if n_blocos > 1:
            fl = FuncoesCaso()
            executar_agente(oc, self.agente, "MODO: LISTAR\n\n" + docs, fl)
            rotulos = fl.rotulos or []
            if len(rotulos) >= settings.extrator_min_para_dividir:
                return self._em_blocos(oc, textos, docs, rotulos, n_blocos)
            registrar(f"{len(rotulos)} disciplina(s) listada(s): extração em uma única chamada")
        return self._unico(oc, textos, docs, "")

    def _unico(self, oc, textos, docs, cabecalho):
        f = FuncoesCaso()
        f.textos = textos
        executar_agente(oc, self.agente, cabecalho + docs, f)
        if f.disciplinas is None:
            raise RuntimeError("extrator não registrou disciplinas")
        self.identificacao = f.identificacao
        return f.disciplinas

    def _em_blocos(self, oc, textos, docs, rotulos, n):
        n = min(n, len(rotulos))
        passo = -(-len(rotulos) // n)
        partes = [rotulos[i:i + passo] for i in range(0, len(rotulos), passo)]
        registrar(f"{len(rotulos)} disciplinas listadas; extração em {len(partes)} bloco(s) paralelo(s): {[len(p) for p in partes]}")

        def bloco(alvo):
            f = FuncoesCaso()
            f.textos = textos
            cab = "MODO: EXTRAIR\nALVO (extraia somente estas):\n" + "\n".join(f"- {r}" for r in alvo) + "\n\n"
            executar_agente(oc, self.agente, cab + docs, f)
            if f.disciplinas is None:
                raise RuntimeError("extrator não registrou disciplinas em um dos blocos")
            return f

        with ThreadPoolExecutor(len(partes)) as ex:
            fs = [fu.result() for fu in [ex.submit(contextvars.copy_context().run, bloco, p) for p in partes]]
        todas = [d for f in fs for d in f.disciplinas]
        unicas = juntar_duplicadas(todas)
        for i, d in enumerate(unicas):
            d.id = f"d{i + 1}"
        self.identificacao = next((f.identificacao for f in fs if any(f.identificacao.values())), {})
        if len(unicas) != len(rotulos):
            registrar(f"atenção: {len(rotulos)} disciplinas listadas e {len(unicas)} extraídas", nivel=logging.WARNING)
        return unicas


class ComparadorFoundry:
    def __init__(self, busca_fabrica, oc=None, agente: str | None = None, hoje=None):
        """busca_fabrica(ppc_versao, curso) -> Busca (filtros fixados pelo backend, não pelo modelo)."""
        self.fabrica, self.oc, self.agente, self.hoje = busca_fabrica, oc, agente or settings.agente_comparador_nome, hoje

    def comparar(self, ctx: ContextoCaso) -> ResultadoComparacao:
        busca: Busca = self.fabrica(ctx.ppc_versao, ctx.curso)
        kw = {"hoje": self.hoje} if self.hoje else {}
        base = FuncoesCaso(busca, **kw)
        pre = self._pre_buscar(base, ctx)
        lotes = self._lotes(ctx.disciplinas)
        registrar(f"comparação em {len(lotes)} lote(s) paralelo(s): {[len(l) for l in lotes]} disciplina(s)")
        oc = self.oc or cliente_openai()

        def rodar(n_lote: int, discs):
            f = FuncoesCaso(busca, **kw)
            ids = {d.id for d in discs}
            pre_l = {"por_disciplina": {k: v for k, v in pre["por_disciplina"].items() if k in ids or k.startswith("_")}}
            usados = {c for v in pre_l["por_disciplina"].values() for c in v}
            pre_l["chunks"] = [c for c in pre["chunks"] if c["chunk_id"] in usados]
            f.contexto.update({k: v for k, v in base.contexto.items() if k in usados})
            entrada = json.dumps({
                "curso": ctx.curso, "aluno": {"nome": ctx.nome, "ra": ctx.ra_mascarado},
                "lote": f"{n_lote + 1} de {len(lotes)}",
                "disciplinas_de_origem": [d.model_dump(exclude_none=True) for d in discs], "ppc_pre_buscado": pre_l,
            }, ensure_ascii=False)
            r = executar_agente(oc, self.agente, entrada, f)
            return f, r

        with ThreadPoolExecutor(len(lotes)) as ex:  # cada lote em seu contexto (progresso do caso preservado)
            futuros = [ex.submit(contextvars.copy_context().run, rodar, n, l) for n, l in enumerate(lotes)]
            resultados = [fu.result() for fu in futuros]
        itens, contexto, execs, textos, matriz = [], {}, [], [], {}
        for f, r in resultados:
            itens += f.propostas
            contexto.update(f.contexto)
            execs += [r.conversa_id, *r.response_ids]
            textos.append(r.texto)
            matriz = matriz or f.matriz
        itens = self.conflitos_entre_lotes(itens, [[p for p in f.propostas] for f, _ in resultados])
        return ResultadoComparacao(itens=itens, contexto=contexto, analise="\n".join(textos), matriz=matriz, execucao_ids=execs)

    def _lotes(self, discs: list[DisciplinaOrigem]) -> list[list[DisciplinaOrigem]]:
        tam = max(1, settings.comparador_tamanho_lote)
        n = min(settings.comparador_paralelismo, max(1, -(-len(discs) // tam)))
        passo = -(-len(discs) // n) if discs else 1
        return [discs[i:i + passo] for i in range(0, len(discs), passo)] or [[]]

    @staticmethod
    def conflitos_entre_lotes(itens, por_lote):
        """Mesma disciplina Mackenzie proposta por lotes diferentes: o lote não via o outro; vai para avaliação humana."""
        donos: dict[str, set[int]] = {}
        for n, ps in enumerate(por_lote):
            for p in ps:
                if p.disciplina_ppc_codigo and p.grupo == "A":
                    donos.setdefault(p.disciplina_ppc_codigo, set()).add(n)
        conflito = {c for c, ls in donos.items() if len(ls) > 1}
        if conflito:
            registrar(f"{len(conflito)} disciplina(s) Mackenzie propostas em mais de um lote; enviadas para avaliação")
        return [p.model_copy(update={"grupo": "C", "regra_aplicada": "conflito_entre_origens",
                                     "justificativa": "[Mesma disciplina Mackenzie proposta com origens de lotes diferentes; "
                                                      "avaliar combinação ou prioridade] " + p.justificativa})
                if p.grupo == "A" and p.disciplina_ppc_codigo in conflito else p for p in itens]

    @staticmethod
    def _pre_buscar(f: FuncoesCaso, ctx: ContextoCaso, paralelo: int = 8) -> dict:
        """Busca no PPC, em paralelo e pelo backend, os trechos de cada disciplina e da matriz (poupa rodadas do agente).
        Os trechos entram em f.contexto, base da validação de citações."""
        def uma(args):
            chave, consulta, tipo, n = args
            try:
                return chave, f.busca(consulta, tipo)[:n]
            except Exception as e:  # noqa: BLE001  (o agente ainda pode buscar sozinho)
                registrar(f"pré-busca falhou para {chave!r} ({type(e).__name__}); o agente buscará sozinho")
                return chave, []
        tarefas = [(d.id, f"{d.nome}. {(d.ementa or '')[:300]}", "disciplina", TOP_POR_DISCIPLINA) for d in ctx.disciplinas]
        tarefas += [("_matriz", f"matriz curricular vigente {ctx.curso} carga horária total do curso", "matriz", 3),
                    ("_regras", "regras de aproveitamento de estudos limite carga horária", "regra_aproveitamento", 2)]
        t0 = time.time()
        with ThreadPoolExecutor(paralelo) as ex:
            resultados = list(ex.map(lambda a: contextvars.copy_context().run(uma, a), tarefas))
        chunks, mapa = {}, {}
        for chave, cs in resultados:
            mapa[chave] = [c.chunk_id for c in cs]
            for c in cs:
                chunks[c.chunk_id] = c
        f.contexto.update(chunks)
        registrar(f"pré-busca no PPC: {len(tarefas)} consultas em {time.time() - t0:.0f}s, {len(chunks)} trechos distintos")
        return {"por_disciplina": mapa,
                "chunks": [c.model_dump(exclude_none=True, exclude={"ppc_versao"}) for c in chunks.values()]}
