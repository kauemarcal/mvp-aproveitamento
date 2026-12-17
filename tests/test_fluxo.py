from config.settings import settings
import pytest
from fastapi.testclient import TestClient

from app.main import criar_app
from config.settings import Regras
from packages.dominio.modelos import Chunk, ItemProposta
from workflow.estados import Estado, TransicaoInvalida, validar_transicao
from workflow.validacao import validar_proposta

PPC = [Chunk(chunk_id="d1", tipo="disciplina", ppc_versao=settings.ppc_versao_ativa, codigo="ALG1",
             nome="Algoritmos", conteudo="Algoritmos: estruturas de controle, vetores e funções.")]
DOC = b"Algoritmos;X1;60;8,0;estruturas de controle e vetores;2025\nCalculo;X2;60;7;;2025\n"


@pytest.fixture
def client(tmp_path):
    return TestClient(criar_app(f"sqlite:///{tmp_path}/t.db", PPC))


def test_fluxo_completo(client):
    r = client.post("/casos", data={"nome": "Ana", "ra": "20214521", "curso": "SI"}, files={"arquivos": ("h.txt", DOC)})
    assert r.status_code == 202
    cid = r.json()["caso_id"]
    assert client.get(f"/casos/{cid}").json()["estado"] == "AGUARDANDO_REVISAO"  # tarefa em segundo plano concluída
    prog = client.get(f"/casos/{cid}/progresso").json()
    assert prog["estado"] == "AGUARDANDO_REVISAO" and any("extração concluída" in e["msg"] for e in prog["eventos"])
    assert client.get(f"/casos/{cid}/progresso", params={"desde": prog["total"]}).json()["eventos"] == []
    assert client.get("/casos/naoexiste/progresso").status_code == 404
    assert "Ana" not in " ".join(e["msg"] for e in prog["eventos"])  # nada de dados pessoais nas mensagens
    props = {p["disciplina_origem_id"]: p for p in client.get(f"/casos/{cid}/propostas").json()}
    assert props["h.txt-0"]["status"] == "aproveitavel"
    assert props["h.txt-1"]["status"] == "requer_analise"  # sem ementa
    assert client.get(f"/casos/{cid}").json()["ra_mascarado"] == "***4521"
    # decisão parcial não avança
    client.post(f"/casos/{cid}/decisoes", json=[{"item_id": "h.txt-0", "acao": "aceitar", "status_final": "aproveitavel"}])
    assert client.get(f"/casos/{cid}").json()["estado"] == "AGUARDANDO_REVISAO"
    assert client.post(f"/casos/{cid}/relatorio").status_code == 409
    client.post(f"/casos/{cid}/decisoes", json=[{"item_id": "h.txt-1", "acao": "rejeitar", "status_final": "nao_aproveitavel"}])
    assert client.post(f"/casos/{cid}/relatorio").json()["estado"] == "CONCLUIDO"
    assert client.get(f"/casos/{cid}/relatorio.docx").content[:2] == b"PK"
    eventos = [a["evento"] for a in client.get(f"/casos/{cid}/auditoria").json()]
    assert "COMPARANDO->AGUARDANDO_REVISAO" in eventos and "RELATORIO->CONCLUIDO" in eventos


def test_upload_invalido(client):
    assert client.post("/casos", data={"nome": "A", "ra": "1", "curso": "SI"}, files={"arquivos": ("a.txt", b"x")}).status_code == 422
    assert client.post("/casos", data={"nome": "A", "ra": "12345", "curso": "SI"}, files={"arquivos": ("a.exe", b"x")}).status_code == 422


def test_transicao_invalida():
    with pytest.raises(TransicaoInvalida):
        validar_transicao(Estado.AGUARDANDO_REVISAO, Estado.CONCLUIDO)


@pytest.mark.parametrize("citacoes", [[], [{"chunk_id": "d1", "trecho": "texto inventado"}], [{"chunk_id": "zz", "trecho": "Algoritmos"}]])
def test_citacao_invalida_rebaixa(citacoes):
    item = ItemProposta(disciplina_origem_id="x", status="aproveitavel", confianca=0.9, justificativa="ok", citacoes=citacoes)
    assert validar_proposta(item, {c.chunk_id: c for c in PPC}, Regras()).status == "requer_analise"


def test_citacao_valida_mantem():
    item = ItemProposta(disciplina_origem_id="x", status="aproveitavel", confianca=0.9, justificativa="ok",
                        citacoes=[{"chunk_id": "d1", "trecho": "estruturas de controle, vetores"}])
    assert validar_proposta(item, {c.chunk_id: c for c in PPC}, Regras()).status == "aproveitavel"


def test_analise_em_texto(client):
    cid = client.post("/casos", data={"nome": "Ana", "ra": "20214521", "curso": "SI"},
                      files={"arquivos": ("h.txt", DOC)}).json()["caso_id"]
    texto = client.get(f"/casos/{cid}/analise").json()["analise"]
    for secao in ["Análise Técnica de Aproveitamento de Estudos", "## 1. Identificação", "## 2. Documentos", "## 3. Critérios",
                  "## 4. Resultado por Disciplina", "## 5. Justificativa", "## 6. Disciplinas Não Aproveitadas",
                  "## 7. Controle de 2/3", "## 8. Tabela-Resumo", "## 9. Conclusão", "| Disciplina Mackenzie |"]:
        assert secao in texto, secao
    assert "***4521" in texto and "20214521" not in texto
    assert "Grupo A: 1 disciplina" in texto
    assert client.get(f"/casos/{cid}/analise.docx").content[:2] == b"PK"


def test_frase_de_decisao_so_quando_o_agente_decide():
    from workflow.validacao import FRASES_DE_DECISAO as F
    assert not F.search("Status: aprovado; dentro de 10 anos. Conteúdos coincidentes.")
    assert not F.search("Disciplina aprovada (2023/2), com carga horária documentada.")
    assert F.search("Aproveitamento deferido.") and F.search("O aproveitamento está aprovado") and F.search("pedido indeferido")
