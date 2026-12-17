"""Fluxo completo pela API com histórico sintético grande (30 disciplinas), com log de progresso."""
import os, pathlib, re, sys, threading, time
os.environ["MODO_SERVICOS"] = "azure"
import httpx, uvicorn
from app.main import criar_app
N = int(sys.argv[1])
ds = sorted(pathlib.Path("pedagogia/disciplinas").rglob("disciplina.md"))[:N]
linhas, ementas = ["FACULDADE EXEMPLO - HISTÓRICO ESCOLAR - Aluna: Ana Teste"], ["EMENTAS"]
for i, p in enumerate(ds):
    t = p.read_text(encoding="utf-8"); nome = t.splitlines()[0][2:]
    em = re.search(r"## Ementa.*?\n\n(.+?)\n\n", t, re.S); em = em.group(1) if em else ""
    linhas.append(f"{nome} | {60+i%4*10} horas | Nota {6+i%4:.1f} | Aprovado | {2020+i%6}/{1+i%2}"); ementas.append(f"{nome}: {em}")
texto = "\n".join(linhas + ementas)
srv = uvicorn.Server(uvicorn.Config(criar_app("sqlite:///:memory:"), port=8767, log_level="warning"))
threading.Thread(target=srv.run, daemon=True).start(); time.sleep(2)
B = "http://localhost:8767"; t0 = time.time()
cid = httpx.post(f"{B}/casos", data={"nome": "Ana Teste", "ra": "20231234", "curso": "Pedagogia"}, files={"arquivos": ("historico.txt", texto.encode())}).json()["caso_id"]
desde = 0
while time.time() - t0 < 1700:
    p = httpx.get(f"{B}/casos/{cid}/progresso", params={"desde": desde}).json()
    for e in p["eventos"]:
        if "buscar_ppc" not in e["msg"] or e["t"] % 1 < 0.5: print(f"+{e['t']:>6.1f}s {e['msg']}", flush=True)
    desde = p["total"]
    if p["estado"] in ("AGUARDANDO_REVISAO", "FALHA"): break
    time.sleep(3)
c = httpx.get(f"{B}/casos/{cid}").json(); ps = httpx.get(f"{B}/casos/{cid}/propostas").json()
import collections
print("FINAL:", c["estado"], c.get("erro"), "| tempo total", round(time.time() - t0), "s | propostas:", len(ps),
      "| por grupo:", dict(collections.Counter(p["grupo"] for p in ps)), "| por status:", dict(collections.Counter(p["status"] for p in ps)))
open("C:/Users/admin/AppData/Local/Temp/claude/s/081025401752/scratchpad/analise30.md","w",encoding="utf-8").write(httpx.get(f"{B}/casos/{cid}/analise").json()["analise"])
srv.should_exit = True

rebaixos = collections.Counter(re.search(r"\[Rebaixado automaticamente: ([^\]]*?)(?: \(|\])", p["justificativa"]).group(1)
                               for p in ps if "Rebaixado automaticamente" in p["justificativa"])
print("MOTIVOS DE REBAIXAMENTO:", dict(rebaixos))
for p in ps:
    if "Rebaixado automaticamente" in p["justificativa"]:
        print(" -", p["justificativa"][:150].replace("\n", " "), "| citações:", [(c["chunk_id"][:6], c["trecho"][:70]) for c in p["citacoes"]][:1]); break
