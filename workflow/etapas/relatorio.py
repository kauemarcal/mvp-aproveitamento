from io import BytesIO

from docx import Document

ROTULO = {"aproveitavel": "Aproveitável", "com_complementacao": "Aproveitável com complementação",
          "nao_aproveitavel": "Não aproveitável", "requer_analise": "Requer análise"}


def _linhas(caso, decisoes: dict[str, dict]):
    nomes = {d["id"]: d["nome"] for d in caso.disciplinas}
    for p in caso.propostas:
        d = decisoes.get(p["disciplina_origem_id"], {})
        yield {
            "disciplina": nomes.get(p["disciplina_origem_id"], p["disciplina_origem_id"]),
            "ppc": p.get("disciplina_ppc_codigo") or "-",
            "sugerido": ROTULO.get(p["status"], p["status"]),
            "final": ROTULO.get(d.get("status_final", ""), d.get("status_final", "-")),
            "acao": d.get("acao", "-"), "por": d.get("decidido_por", "-"),
            "em": str(d.get("decidido_em", "-")), "just": d.get("justificativa") or "",
            "citacoes": p.get("citacoes", []),
        }


def gerar_markdown(caso, decisoes: dict[str, dict]) -> str:
    out = [f"# Relatório de aproveitamento de estudos", "",
           f"- Aluno: {caso.nome} (RA {caso.ra_mascarado})", f"- Caso: {caso.id}",
           f"- Versão do PPC: {caso.ppc_versao}", ""]
    for l in _linhas(caso, decisoes):
        out += [f"## {l['disciplina']}", f"- Disciplina do PPC: {l['ppc']}",
                f"- Sugestão do agente: {l['sugerido']}", f"- Decisão final: {l['final']} ({l['acao']})",
                f"- Decidido por: {l['por']} em {l['em']}"]
        if l["just"]:
            out.append(f"- Justificativa do coordenador: {l['just']}")
        for c in l["citacoes"]:
            out.append(f"- Citação [{c['chunk_id']}]: \"{c['trecho']}\"")
        out.append("")
    return "\n".join(out)


def gerar_docx(caso, decisoes: dict[str, dict]) -> bytes:
    doc = Document()
    doc.add_heading("Relatório de aproveitamento de estudos", 0)
    doc.add_paragraph(f"Aluno: {caso.nome} (RA {caso.ra_mascarado})\nCaso: {caso.id}\n"
                      f"Versão do PPC: {caso.ppc_versao}")
    t = doc.add_table(rows=1, cols=5)
    t.style = "Table Grid"
    for i, h in enumerate(["Disciplina", "PPC", "Sugestão", "Decisão final", "Decidido por"]):
        t.rows[0].cells[i].text = h
    ls = list(_linhas(caso, decisoes))
    for l in ls:
        r = t.add_row().cells
        for i, v in enumerate([l["disciplina"], l["ppc"], l["sugerido"], l["final"], f"{l['por']} ({l['em']})"]):
            r[i].text = v
    for l in ls:
        if l["citacoes"] or l["just"]:
            doc.add_heading(l["disciplina"], 2)
            if l["just"]:
                doc.add_paragraph(f"Justificativa: {l['just']}")
            for c in l["citacoes"]:
                doc.add_paragraph(f"[{c['chunk_id']}] \"{c['trecho']}\"", style="List Bullet")
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
