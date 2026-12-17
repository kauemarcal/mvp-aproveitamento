"""Executa a tela com Streamlit AppTest contra uma API em memória (modo fake)."""
import os, threading, time
os.environ["MODO_SERVICOS"] = "fake"
import uvicorn
from app.main import criar_app
from config.settings import settings
from packages.dominio.modelos import Chunk
base = [Chunk(chunk_id="d1", tipo="disciplina", ppc_versao=settings.ppc_versao_ativa, codigo="ALG1", nome="Algoritmos",
              conteudo="Algoritmos: estruturas de controle, vetores e funções.")]
srv = uvicorn.Server(uvicorn.Config(criar_app("sqlite:///:memory:", base), port=8765, log_level="error"))
threading.Thread(target=srv.run, daemon=True).start(); time.sleep(2)
os.environ["API_URL"] = "http://localhost:8765"
import httpx
r = httpx.post("http://localhost:8765/casos", data={"nome": "Ana", "ra": "20214521", "curso": "Pedagogia"},
               files={"arquivos": ("h.txt", b"Algoritmos;X1;60;8,0;estruturas de controle e vetores;2025\n")})
cid = r.json()["caso_id"]; time.sleep(1.5)
from streamlit.testing.v1 import AppTest
at = AppTest.from_file("../app/ui/revisao.py", default_timeout=30).run()
print("1a renderização, exceções:", len(at.exception))
at.session_state["caso"] = cid
at.run()
print("com caso, exceções:", [e.value for e in at.exception], "| expanders:", len(at.expander), "| botões:", [b.label for b in at.button])
at.session_state["caso"] = "inexistente"; at.run()
print("caso inexistente, exceções:", len(at.exception), "| avisos:", [w.value[:40] for w in at.warning])
srv.should_exit = True
