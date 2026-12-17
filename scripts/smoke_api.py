import os, time
os.environ["MODO_SERVICOS"] = "azure"
from fastapi.testclient import TestClient
from app.main import criar_app
HIST = open("scripts/smoke_real.py", encoding="utf-8").read().split('HIST = """')[1].split('"""')[0]
c = TestClient(criar_app("sqlite:///:memory:"), raise_server_exceptions=False)
t = time.time()
r = c.post("/casos", data={"nome": "Ana Teste", "ra": "20231234", "curso": "Pedagogia"}, files={"arquivos": ("historico.txt", HIST.encode())})
print(r.status_code, r.json(), round(time.time() - t), "s"); cid = r.json()["caso_id"]
ps = c.get(f"/casos/{cid}/propostas").json()
for p in ps: print(p["disciplina_origem_id"], p["status"], p["grupo"], p["regra_aplicada"], "|", p["justificativa"][:230], "|", p["citacoes"])
dec = [{"item_id": p["disciplina_origem_id"], "acao": "aceitar", "status_final": p["status"]} for p in ps]
print(c.post(f"/casos/{cid}/decisoes", json=dec).json())
print(c.post(f"/casos/{cid}/relatorio").json()["estado"], len(c.get(f"/casos/{cid}/relatorio.docx").content), "bytes docx")
print([a["evento"] for a in c.get(f"/casos/{cid}/auditoria").json()])
