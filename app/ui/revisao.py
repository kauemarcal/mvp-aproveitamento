"""Tela de revisão (Streamlit). Uso: streamlit run app/ui/revisao.py  (API em API_URL)."""
import os
import time

import httpx
import streamlit as st

API = os.getenv("API_URL", "http://localhost:8000")
H = {"X-Usuario": os.getenv("USUARIO", "coordenador-dev")}

st.title("Aproveitamento de estudos")
with st.sidebar:
    st.subheader("Novo caso")
    nome, ra, curso = st.text_input("Nome"), st.text_input("RA"), st.text_input("Curso")
    arqs = st.file_uploader("Documentos", accept_multiple_files=True)
    if st.button("Criar caso") and arqs:
        try:
            r = httpx.post(f"{API}/casos", headers=H, data={"nome": nome, "ra": ra, "curso": curso},
                           files=[("arquivos", (a.name, a.getvalue())) for a in arqs], timeout=120)
        except httpx.HTTPError as e:
            st.error(f"Falha ao falar com a API ({API}): {e}")
        else:
            if r.is_success:
                st.session_state["caso"] = r.json()["caso_id"]
                st.session_state["eventos"] = []
                st.rerun()
            else:
                st.error(r.text)
    st.session_state["caso"] = st.text_input("ID do caso", st.session_state.get("caso", ""))

cid = st.session_state.get("caso")
EM_PROCESSAMENTO = {"INTAKE", "EXTRAINDO", "COMPARANDO"}
if cid:
    pr = httpx.get(f"{API}/casos/{cid}/progresso", params={"desde": len(st.session_state.get("eventos", []))})
    if pr.is_success:
        p = pr.json()
        st.session_state["eventos"] = st.session_state.get("eventos", []) + p["eventos"]
        if p["estado"] in EM_PROCESSAMENTO:
            ev = st.session_state["eventos"]
            ultimo = ev[-1]["t"] if ev else 0
            st.info(f"Processando: **{p['estado']}** · {p['decorrido_s']:.0f}s decorridos · último evento há {p['decorrido_s'] - ultimo:.0f}s. "
                    "Cada rodada do modelo pode levar de 30 s a alguns minutos.")
            st.code("\n".join(f"{e['hora']} (+{e['t']:>6.1f}s) {e['msg']}" + (f"  [{e['detalhe']}]" if e.get("detalhe") else "")
                              for e in ev[-60:]) or "aguardando...", language=None)
            time.sleep(3)
            st.rerun()
    if st.session_state.get("eventos"):
        with st.expander("Log do processamento"):
            st.code("\n".join(f"{e['hora']} (+{e['t']:>6.1f}s) {e['msg']}" + (f"  [{e['detalhe']}]" if e.get("detalhe") else "")
                              for e in st.session_state["eventos"]), language=None)
    resp = httpx.get(f"{API}/casos/{cid}")
    if not resp.is_success:
        st.warning("Caso não encontrado. Os casos ficam só em memória e somem quando a API é reiniciada.")
        st.stop()
    c = resp.json()
    st.caption(f"{c['nome']} · RA {c['ra_mascarado']} · PPC {c['ppc_versao']} · **{c['estado']}**")
    if c["estado"] == "FALHA":
        e = c.get("erro") or {}
        st.error(f"O processamento falhou na etapa {e.get('etapa', '?')}: {e.get('erro', '?')}")
        if e.get("mensagem"):
            st.code(e["mensagem"])
        st.stop()
    if c["estado"] in EM_PROCESSAMENTO:
        st.stop()
    a = httpx.get(f"{API}/casos/{cid}/analise")
    texto = a.json().get("analise", "") if a.is_success else ""
    if not texto:
        st.info("A análise ainda não está disponível.")
        st.stop()
    d = httpx.get(f"{API}/casos/{cid}/analise.docx")
    col1, col2, _ = st.columns([1, 1, 3])
    col1.download_button("Baixar DOCX", d.content if d.is_success else b"", f"analise-{cid}.docx", disabled=not d.is_success)
    col2.download_button("Baixar Markdown", texto, f"analise-{cid}.md")
    st.markdown(texto)
    with st.expander("Dados estruturados (técnico)"):
        st.json(httpx.get(f"{API}/casos/{cid}/propostas").json(), expanded=False)
