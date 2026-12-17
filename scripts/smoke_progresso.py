import os, threading, time
os.environ["MODO_SERVICOS"] = "azure"
import httpx, uvicorn
from app.main import criar_app
HIST = open("scripts/smoke_real.py", encoding="utf-8").read().split('HIST = """')[1].split('"""')[0]
srv = uvicorn.Server(uvicorn.Config(criar_app("sqlite:///:memory:"), port=8766, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start(); time.sleep(2)
B = "http://localhost:8766"
r = httpx.post(f"{B}/casos", data={"nome": "Ana Teste", "ra": "20231234", "curso": "Pedagogia"}, files={"arquivos": ("historico.txt", HIST.encode())})
cid, desde, t0 = r.json()["caso_id"], 0, time.time()
print("POST em", round(time.time() - t0, 1), "s ->", r.status_code)
while time.time() - t0 < 520:
    p = httpx.get(f"{B}/casos/{cid}/progresso", params={"desde": desde}).json()
    for e in p["eventos"]: print(f"+{e['t']:>6.1f}s {e['msg']}" + (f"  [{e['detalhe']}]" if e["detalhe"] else ""))
    desde = p["total"]
    if p["estado"] in ("AGUARDANDO_REVISAO", "FALHA"): break
    time.sleep(2)
c = httpx.get(f"{B}/casos/{cid}").json(); print("FINAL:", c["estado"], c.get("erro"))
srv.should_exit = True
