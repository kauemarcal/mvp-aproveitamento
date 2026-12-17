import json
from datetime import date
from types import SimpleNamespace as NS

from agente.execucao import executar_agente
from agente.funcoes import FuncoesCaso
from config.settings import Regras
from packages.dominio.modelos import Chunk, ContextoCaso, DisciplinaOrigem
from packages.regras.prazo import mais_de_10_anos
from persistencia.db import CasoDB
from workflow.orquestrador import Orquestrador
from workflow.servicos import ComparadorFake, ExtratorFake, LeitorFake

HOJE = date(2026, 12, 15)
CH = Chunk(chunk_id="c1", tipo="disciplina", ppc_versao="v", codigo="ALG1", nome="Algoritmos",
           conteudo="Algoritmos: estruturas de controle, vetores e funções.")


def test_prazo_10_anos():
    assert mais_de_10_anos(2015, 2, HOJE)["mais_de_10_anos"] is True
    assert mais_de_10_anos(2016, 2, HOJE)["mais_de_10_anos"] is False
    assert mais_de_10_anos(2016, 1, HOJE)["mais_de_10_anos"] is True  # 30/06/2016 < 15/12/2016


def test_ferramentas_de_data_usam_relogio_do_backend():
    f = FuncoesCaso(hoje=lambda: HOJE)
    assert f.chamar("obter_data_atual", {})["data"] == "2026-12-15"
    assert f.chamar("verificar_prazo_10_anos", {"ano_conclusao": 2010})["mais_de_10_anos"] is True
    assert "erro" in f.chamar("verificar_prazo_10_anos", {})
    assert "erro" in f.chamar("nao_existe", {})


def test_registrar_proposta_invalida_devolve_erro_ao_agente():
    f = FuncoesCaso()
    assert "erro" in f.chamar("registrar_proposta", {"ids_origem": ["a"], "grupo": "Z", "confianca": 0.5,
                                                       "justificativa": "x", "citacoes": []})
    assert f.chamar("registrar_proposta", {"ids_origem": ["a"], "grupo": "A", "confianca": 0.5,
                                           "justificativa": "x", "citacoes": []})["ok"]


def _orq(sessao, discs):
    class Ext:
        def extrair(self, t): return discs
    return Orquestrador(sessao, LeitorFake(), Ext(), ComparadorFake([CH]), Regras(), "v")


def _rodar(sessionmaker, discs):
    s = sessionmaker()
    o = _orq(s, discs)
    caso = o.criar_caso("Ana", "12345", "SI", {"a.txt": b"x"}, "t")
    o.processar(caso, {"a.txt": b"x"})
    return {p["disciplina_origem_id"]: p for p in caso.propostas}


def d(i, **k):
    base = dict(id=i, nome="Algoritmos", carga_horaria=60, ementa="x", ano_conclusao=2025, nota_ou_conceito="8", situacao="Aprovado")
    return DisciplinaOrigem(**{**base, **k})


def test_r1_sem_carga_horaria_vira_grupo_b(tmp_path):
    from persistencia.db import criar_sessionmaker
    p = _rodar(criar_sessionmaker(f"sqlite:///{tmp_path}/a.db"), [d("1", carga_horaria=None)])
    assert p["1"]["grupo"] == "B" and p["1"]["regra_aplicada"] == "R1" and p["1"]["status"] == "nao_aproveitavel"


def test_r3_mais_de_10_anos_vira_grupo_c(tmp_path):
    from persistencia.db import criar_sessionmaker
    p = _rodar(criar_sessionmaker(f"sqlite:///{tmp_path}/b.db"), [d("1", ano_conclusao=2005)])
    assert p["1"]["grupo"] == "C" and p["1"]["regra_aplicada"] == "R3"


def test_executar_agente_responde_function_calls():
    chamadas = []

    def resp(i, output, texto=""):
        return NS(id=f"r{i}", output=output, output_text=texto)

    class Resp:
        def create(self, **kw):
            chamadas.append(kw)
            if len(chamadas) == 1:
                return resp(1, [NS(type="function_call", call_id="k1", name="obter_data_atual", arguments="{}")])
            return resp(2, [NS(type="message")], "fim")

    oc = NS(conversations=NS(create=lambda: NS(id="cv")), responses=Resp())
    r = executar_agente(oc, "ag", "oi", FuncoesCaso(hoje=lambda: HOJE))
    saida = chamadas[1]["input"][0]
    assert r.texto == "fim" and saida["call_id"] == "k1" and json.loads(saida["output"])["data"] == "2026-12-15"


def test_r2_usa_ch_em_horas_relogio_do_indice(tmp_path):
    """Origem 70 h: passa contra 63,33 h/r (índice) e falharia contra 76 h/a declarado pelo agente."""
    from persistencia.db import criar_sessionmaker
    from packages.dominio.modelos import ItemProposta
    s = criar_sessionmaker(f"sqlite:///{tmp_path}/c.db")()
    o = _orq(s, [])
    ch = Chunk(chunk_id="c1", tipo="disciplina", ppc_versao="v", codigo="ALG1", nome="Algoritmos",
               conteudo="Algoritmos: estruturas de controle, vetores e funções.", ch_h_relogio=63.33)
    item = ItemProposta(disciplina_origem_id="1", ids_origem=["1"], grupo="A", status="requer_analise", confianca=0.9,
                        justificativa="ok", disciplina_ppc_codigo="ALG1", ch_ppc=76,
                        citacoes=[{"chunk_id": "c1", "trecho": "estruturas de controle, vetores"}])
    r = o._aplicar_regras(item, {"1": d("1", carga_horaria=70)}, {"c1": ch})
    assert r["grupo"] == "A" and r["status"] == "aproveitavel"
    r = o._aplicar_regras(item, {"1": d("1", carga_horaria=60)}, {"c1": ch})
    assert r["grupo"] == "B" and r["regra_aplicada"] == "R2"


def test_citacao_com_reticencias_literais_e_aceita():
    from workflow.validacao import citacao_valida
    ctx = {"c1": CH}
    assert citacao_valida("c1", "Algoritmos [...] vetores e funções", ctx)
    assert not citacao_valida("c1", "Algoritmos [...] recursividade avançada", ctx)


import pytest


@pytest.mark.parametrize("sit,grupo,regra", [("Reprovado", "B", "status_inadequado"), ("DP", "B", "status_inadequado"),
                                              ("Cursando", "B", "status_inadequado"), ("Dispensado", "C", "status_ja_aproveitada"),
                                              (None, "C", "status_ausente")])
def test_situacao_academica_eliminatoria(tmp_path, sit, grupo, regra):
    from persistencia.db import criar_sessionmaker
    p = _rodar(criar_sessionmaker(f"sqlite:///{tmp_path}/{grupo}{regra}.db"), [d("1", situacao=sit)])
    assert p["1"]["grupo"] == grupo and p["1"]["regra_aplicada"] == regra


def test_registrar_proposta_sem_citacoes_e_aceito_para_grupo_b():
    f = FuncoesCaso()
    assert f.chamar("registrar_proposta", {"ids_origem": ["a"], "grupo": "B", "confianca": 0.6, "justificativa": "sem CH"})["ok"]


def test_execucao_repete_em_conversa_nova_apos_erro_transitorio(monkeypatch):
    import httpx, openai
    monkeypatch.setattr("agente.execucao.time.sleep", lambda s: None)
    conversas, f = [], FuncoesCaso(hoje=lambda: HOJE)
    f.chamar("registrar_proposta", {"ids_origem": ["lixo"], "grupo": "B", "confianca": 0.5, "justificativa": "x"})

    class Resp:
        def create(self, **kw):
            if len(conversas) == 1:  # 1ª conversa falha com 5xx
                raise openai.InternalServerError("boom", response=httpx.Response(500, request=httpx.Request("POST", "http://x")), body=None)
            return NS(id="r", output=[NS(type="message")], output_text="ok")

    def nova():
        conversas.append(1)
        return NS(id=f"cv{len(conversas)}")

    r = executar_agente(NS(conversations=NS(create=nova), responses=Resp()), "ag", "oi", f)
    assert r.texto == "ok" and len(conversas) == 2 and f.propostas == []  # estado da tentativa abandonada foi limpo


def test_chamada_em_segundo_plano_consulta_ate_concluir(monkeypatch):
    import httpx, openai, pytest
    from agente import execucao
    monkeypatch.setattr(execucao.time, "sleep", lambda s: None)
    estados = iter(["in_progress", "in_progress", "completed"])
    consultas = []

    def retrieve(i):
        consultas.append(i)
        if len(consultas) == 2:  # uma queda de rede no meio: consulta de novo o MESMO id, sem recomeçar
            raise openai.APIConnectionError(request=httpx.Request("GET", "http://x"))
        return NS(id=i, status=next(estados), output=[], output_text="x")

    oc = NS(responses=NS(create=lambda **kw: NS(id="r1", status="queued"), retrieve=retrieve))
    assert execucao._criar(oc, "ag").status == "completed" and set(consultas) == {"r1"}
    falho = NS(responses=NS(create=lambda **kw: NS(id="r2", status="queued"),
                            retrieve=lambda i: NS(id=i, status="failed", error="boom")))
    with pytest.raises(RuntimeError):
        execucao._criar(falho, "ag")


def test_limite_de_tokens_espera_e_repete_so_a_rodada(monkeypatch):
    from agente import execucao
    esperas = []
    monkeypatch.setattr(execucao.time, "sleep", lambda s: esperas.append(s))
    respostas = iter([NS(id="a", status="queued"), NS(id="b", status="queued")])
    resultados = {"a": NS(id="a", status="failed", error=NS(code="rate_limit_exceeded", message="tpm")),
                  "b": NS(id="b", status="completed", output=[], output_text="ok")}
    oc = NS(responses=NS(create=lambda **kw: next(respostas), retrieve=lambda i: resultados[i]))
    assert execucao._criar_com_espera(oc, "ag").id == "b"
    assert 20 in esperas  # esperou 20 s antes de repetir a rodada


def test_registrar_propostas_em_lote():
    from agente.funcoes import FuncoesCaso
    f = FuncoesCaso()
    ok = {"ids_origem": ["a"], "grupo": "B", "confianca": 0.6, "justificativa": "x"}
    r = f.chamar("registrar_propostas", {"propostas": [ok, {**ok, "ids_origem": ["b"]}, {**ok, "grupo": "Z"}]})
    assert r["registradas"] == 2 and not r["ok"] and r["erros"][0]["indice"] == 2


def test_recortar_ementa_por_ancoras():
    from agente.funcoes import recortar_ementa
    t = {"h.txt": "Didática | 60h\nEMENTAS\nDidática: conceito de\ndidática, planejamento e avaliação. Fim da ementa aqui.\nSociologia: outra coisa"}
    r = recortar_ementa(t, "conceito de didática, planejamento", "avaliação. Fim da ementa aqui.")
    assert r.startswith("conceito de\ndidática") and r.endswith("ementa aqui.") and "Sociologia" not in r
    assert recortar_ementa(t, "texto que não existe", None) is None
    assert recortar_ementa(t, None, None) is None


def test_registrar_disciplinas_resolve_ementa_e_conflito_entre_lotes():
    from agente.funcoes import FuncoesCaso
    from packages.dominio.modelos import ItemProposta
    from workflow.foundry import ComparadorFoundry
    f = FuncoesCaso()
    f.textos = {"h.txt": "Lógica: estudo de proposições e demonstrações formais. Fim"}
    f.chamar("registrar_disciplinas", {"disciplinas": [{"nome": "Lógica", "ementa_inicio": "estudo de proposições", "ementa_fim": "formais. Fim"}]})
    assert f.disciplinas[0].ementa == "estudo de proposições e demonstrações formais. Fim"
    mk = lambda i, cod, g: ItemProposta(disciplina_origem_id=i, ids_origem=[i], grupo=g, status="requer_analise", confianca=.9, justificativa="x", disciplina_ppc_codigo=cod)  # noqa: E731
    a, b, c = mk("1", "X", "A"), mk("2", "X", "A"), mk("3", "Y", "A")
    out = ComparadorFoundry.conflitos_entre_lotes([a, b, c], [[a], [b, c]])
    assert [p.grupo for p in out] == ["C", "C", "A"]


def test_extracao_em_blocos(monkeypatch):
    import workflow.foundry as wf
    nomes = [f"Disc {i}" for i in range(15)]

    def fake(oc, agente, entrada, f, **kw):
        if entrada.startswith("MODO: LISTAR"):
            f.chamar("listar_disciplinas", {"rotulos": [f"{n} - 2024/1" for n in nomes]})
        else:
            alvo = [l[2:].split(" - ")[0] for l in entrada.splitlines() if l.startswith("- ")]
            f.chamar("registrar_disciplinas", {"disciplinas": [{"nome": n, "carga_horaria": 60} for n in alvo], "ies_origem": "X"})
    monkeypatch.setattr(wf, "executar_agente", fake)
    out = wf.ExtratorFoundry(oc=object()).extrair({"h.txt": "texto"})
    assert [d.nome for d in out] == nomes and [d.id for d in out] == [f"d{i + 1}" for i in range(15)]
