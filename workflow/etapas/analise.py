"""Texto final da análise técnica (formato do documento de referência), montado no backend.

Os fatos (grupo, regra, 2/3, totais) vêm das propostas já validadas pelas regras determinísticas; a narrativa por
disciplina (conteúdo, comparação, justificativa) vem do agente. Assim o texto nunca contradiz as regras.
"""
from datetime import date
from io import BytesIO

from config.settings import Regras
from packages.regras import prazo

ROTULO_GRUPO = {"A": "A – RECOMENDADA", "B": "B – NÃO RECOMENDADA", "C": "C – AVALIAÇÃO NECESSÁRIA"}
REGRA_TXT = {
    "R1": "R1 – sem carga horária comprovada", "R2": "R2 – carga de origem menor que a da disciplina Mackenzie",
    "R3": "R3 – concluída há mais de 10 anos", "status_inadequado": "situação acadêmica não aprovada (critério eliminatório)",
    "status_ausente": "situação acadêmica ausente", "status_ja_aproveitada": "disciplina já aproveitada/dispensada",
    "sem_data_conclusao": "sem data de conclusão", "origem_desconhecida": "disciplina de origem não identificada",
    "conflito_entre_origens": "mesma disciplina Mackenzie com origens concorrentes; avaliar combinação ou prioridade",
    "validacao_backend": "citação do PPC não validada ou ementa ausente",
}


def _n(v) -> str:
    if v is None:
        return "não informada"
    t = f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) and v != int(v) else f"{int(v):,}"
    return t.replace(",", "§").replace(".", ",").replace("§", ".")


def _h(v) -> str:
    return "—" if v is None else f"{_n(v)}h"


def _origem_txt(o: dict) -> str:
    cod = f"{o['codigo']} – " if o.get("codigo") else ""
    partes = [f"{o['instituicao']}" if o.get("instituicao") else None, _h(o.get("carga_horaria")) if o.get("carga_horaria") else "sem carga horária",
              o.get("situacao") or "situação não informada", f"nota/conceito {o['nota_ou_conceito']}" if o.get("nota_ou_conceito") else None,
              (f"{o['ano_conclusao']}" + (f"/{o['semestre']}" if o.get("semestre") else "")) if o.get("ano_conclusao") else "ano não informado"]
    return f"{cod}{o['nome']} ({', '.join(p for p in partes if p)})"


def _motivo(p: dict) -> str:
    r = p.get("regra_aplicada") or ""
    if not r and p.get("grupo") == "A":
        return "documentação completa, carga horária igual ou superior, conteúdo compatível, menos de 10 anos"
    return REGRA_TXT.get(r, r) or "—"


def gerar_analise(caso, regras: Regras, hoje: date | None = None) -> str:
    hoje = hoje or prazo.hoje()
    ctx = caso.contexto or {}
    ident, matriz, docs = ctx.get("identificacao") or {}, ctx.get("matriz") or {}, ctx.get("documentos") or []
    origens = {d["id"]: d for d in caso.disciplinas}
    props = caso.propostas
    ies = ident.get("ies_origem") or next((d["instituicao"] for d in caso.disciplinas if d.get("instituicao")), None) or "não identificada"
    arquivos = ", ".join(f"{d['arquivo']}" for d in docs) or ", ".join(caso.arquivos)
    out = ["# Análise Técnica de Aproveitamento de Estudos", "",
           f"**Aluno:** {caso.nome}  ", f"**RA:** {caso.ra_mascarado}  ", f"**Curso de destino:** {caso.curso} – Mackenzie  ",
           f"**IES de origem:** {ies}  ", f"**Ano/semestre de ingresso (origem):** {ident.get('ingresso_origem') or 'não informado nos documentos'}  ",
           f"**Documentos analisados:** {arquivos}  ", f"**Data da análise:** {hoje.strftime('%d/%m/%Y')} (versão do PPC: {caso.ppc_versao})", ""]

    # 1. Identificação do curso
    cargas = matriz.get("cargas_totais") or []
    out += ["## 1. Identificação do Curso de Destino (Mackenzie)", "", f"- **Curso:** {caso.curso}",
            f"- **Matriz curricular vigente:** {matriz.get('descricao') or 'não registrada pelo agente'}"]
    for c in cargas:
        out.append(f"- **Carga horária total da matriz ({c['modalidade']}):** {_h(c['horas'])}")
    out += ["- **Limite de aproveitamento:** 2/3 da carga horária total da matriz (R4)",
            f"- **Componentes curriculares e conteúdos programáticos:** conforme PPC {caso.ppc_versao}"]
    if matriz.get("observacoes"):
        out.append(f"- **Observações:** {matriz['observacoes']}")
    out.append("")

    # 2. Documentos
    out += ["## 2. Documentos do Aluno e Condição de Leitura", ""]
    for d in docs:
        out.append(f"- **{d['arquivo']}:** lido ({d['caracteres']:,} caracteres extraídos)".replace(",", "."))
    sem_ementa = [origens[x["disciplina_id"]]["nome"] for x in caso.pendencias if x["campo"] == "ementa" and x["disciplina_id"] in origens]
    sem_ch = [origens[x["disciplina_id"]]["nome"] for x in caso.pendencias if x["campo"] == "carga_horaria" and x["disciplina_id"] in origens]
    baixa = [d["nome"] for d in caso.disciplinas if d.get("confianca_extracao", 1) < regras.confianca_minima]
    out.append(f"- **Disciplinas identificadas nos documentos:** {len(caso.disciplinas)}")
    lim = []
    if sem_ementa:
        lim.append(f"sem conteúdo programático: {', '.join(sem_ementa)}")
    if sem_ch:
        lim.append(f"sem carga horária: {', '.join(sem_ch)}")
    if baixa:
        lim.append(f"leitura com baixa confiança: {', '.join(baixa)}")
    out += [f"- **Limitações:** {'; '.join(lim) if lim else 'não há pendências documentais para as disciplinas analisadas.'}", ""]

    # 3. Regras
    out += ["## 3. Critérios Elencados e Regras Aplicadas", "", "**Regras prioritárias**", "",
            "- R1: Sem carga horária comprovada: NÃO RECOMENDADA (GRUPO B)",
            "- R2: Carga de origem (individual ou somada) menor que a Mackenzie: NÃO RECOMENDADA (GRUPO B)",
            "- R3: Disciplinas com mais de 10 anos: GRUPO C (candidata à proficiência) ou B (sem carga)",
            "- R4: Limite de aproveitamento: 2/3 da carga horária total da matriz",
            "- R5: Tabela-resumo obrigatória", "", "**Critérios eliminatórios**", "",
            "- Apenas disciplinas comprovadamente aprovadas, com carga horária e conteúdo programático verificável, são consideradas.",
            "- Disciplinas reprovadas, em curso, trancadas, canceladas ou com situação ausente/ambígua não fundamentam aproveitamento.", ""]

    # 4. Resultado por disciplina
    ordem = {"A": 0, "C": 1, "B": 2}
    ordenadas = sorted(props, key=lambda p: ordem.get(p.get("grupo") or "C", 1))
    out += ["## 4. Resultado por Disciplina", ""]
    for i, p in enumerate(ordenadas, 1):
        os_ = [origens[x] for x in (p.get("ids_origem") or [p["disciplina_origem_id"]]) if x in origens]
        ppc_nome = p.get("disciplina_ppc_nome") or "sem correspondência identificada na matriz"
        ch = (p.get("regras") or {}).get("ch_ppc") or p.get("ch_ppc")
        out += [f"### {i}. {ppc_nome}", ""]
        out.append(f"- **Mackenzie:** {ppc_nome}" + (f" ({p['disciplina_ppc_codigo']})" if p.get("disciplina_ppc_codigo") else "") + (f", {_h(ch)}" if ch else ""))
        for o in os_:
            out.append(f"- **Origem:** {_origem_txt(o)}")
        out += [f"- **Conteúdo programático:** {p.get('conteudo_programatico_origem') or 'não informado pelo agente'}",
                f"- **Comparação com o PPC Mackenzie:** {p.get('comparacao_ppc') or 'não informada pelo agente'}",
                f"- **Percentual de equivalência:** {_n(p['percentual_equivalencia']) + '%' if p.get('percentual_equivalencia') is not None else 'não calculado'}",
                f"- **Grupo:** {ROTULO_GRUPO.get(p.get('grupo'), p.get('grupo'))}",
                f"- **Regra aplicada:** {_motivo(p)}",
                f"- **Justificativa:** {p.get('justificativa') or '—'}"]
        for c in p.get("citacoes") or []:
            out.append(f"- **Evidência no PPC** [{c['chunk_id']}]: “{c['trecho']}”")
        out.append("")

    # 5. Justificativa técnica
    A = [p for p in props if p.get("grupo") == "A"]
    B = [p for p in props if p.get("grupo") == "B"]
    C = [p for p in props if p.get("grupo") == "C"]
    antigas = [p for p in props if (p.get("regras") or {}).get("mais_de_10_anos")]
    out += ["## 5. Justificativa Técnica", "",
            f"- **Resultado geral:** {len(A)} disciplina(s) recomendada(s) (Grupo A), {len(C)} com avaliação necessária (Grupo C) e {len(B)} não recomendada(s) (Grupo B), de {len(props)} analisada(s).",
            f"- **Carga horária:** conferida em horas-relógio contra a matriz vigente; soma das origens igual ou superior à Mackenzie exigida para o Grupo A (R2 aplicada pelo sistema).",
            f"- **Regra temporal:** referência em {hoje.strftime('%d/%m/%Y')}; {len(antigas)} disciplina(s) concluída(s) há mais de 10 anos (R3).",
            "- **Status:** apenas disciplinas comprovadamente aprovadas fundamentam recomendação.",
            "- **Evidências:** documentos do aluno e trechos do PPC citados em cada disciplina.", ""]

    # 6. Não aproveitadas / pendências
    nome = lambda p: next(iter([origens[x]["nome"] for x in (p.get("ids_origem") or [p["disciplina_origem_id"]]) if x in origens]), "?")  # noqa: E731
    out += ["## 6. Disciplinas Não Aproveitadas / Pendências", ""]
    out.append("**6.1 Proficiência (Grupo C, mais de 10 anos):**")
    out += [f"- {nome(p)} → {p.get('disciplina_ppc_nome') or 'sem correspondência'}: {p.get('justificativa')}" for p in C if (p.get("regras") or {}).get("mais_de_10_anos")] or ["- Não há."]
    out += ["", "**6.2 Avaliação necessária (demais casos do Grupo C):**"]
    out += [f"- {nome(p)} → {p.get('disciplina_ppc_nome') or 'sem correspondência'}: {_motivo(p)}. {p.get('justificativa')}" for p in C if not (p.get("regras") or {}).get("mais_de_10_anos")] or ["- Não há."]
    out += ["", "**6.3 Não aproveitadas (Grupo B):**"]
    out += [f"- {nome(p)} → {p.get('disciplina_ppc_nome') or 'sem correspondência'}: {_motivo(p)}. {p.get('justificativa')}" for p in B] or ["- Não há."]
    out += ["", "**6.4 Pendências documentais:**"]
    out += [f"- Sem conteúdo programático: {', '.join(sem_ementa)}" if sem_ementa else "- Sem conteúdo programático: não identificadas.",
            f"- Sem carga horária: {', '.join(sem_ch)}" if sem_ch else "- Sem carga horária: não identificadas.", ""]

    # 7. Controle de 2/3
    rec = sum(float((p.get("regras") or {}).get("ch_ppc") or p.get("ch_ppc") or 0) for p in A)
    out += ["## 7. Controle de 2/3 da Carga Horária", ""]
    if cargas:
        for c in cargas:
            lim_h = c["horas"] * 2 / 3
            pct = rec / lim_h * 100 if lim_h else 0
            sit = "LIMITE ULTRAPASSADO – encaminhar priorização ao coordenador" if rec > lim_h else "dentro do limite"
            out += [f"**Modalidade {c['modalidade']}**", f"- Carga total da matriz: {_h(c['horas'])}", f"- Limite de aproveitamento (2/3): {_h(round(lim_h, 2))}",
                    f"- Carga recomendada (Grupo A): {_h(round(rec, 2))}", f"- Percentual do limite utilizado: {pct:.1f}%".replace(".", ","),
                    f"- Saldo: {_h(round(lim_h - rec, 2))}", f"- Situação: {sit}", ""]
    else:
        out += [f"- Carga recomendada (Grupo A): {_h(round(rec, 2))}", "- Carga total da matriz não registrada: controle de 2/3 pendente de confirmação.", ""]

    # 8. Tabela-resumo
    out += ["## 8. Tabela-Resumo", "", "| Disciplina Mackenzie | CH Mackenzie | Disciplina(s) de Origem | CH Origem | % Equiv. | Grupo | Regra/Motivo |", "|---|---|---|---|---|---|---|"]
    for p in ordenadas:
        os_ = [origens[x] for x in (p.get("ids_origem") or [p["disciplina_origem_id"]]) if x in origens]
        ch = (p.get("regras") or {}).get("ch_ppc") or p.get("ch_ppc")
        orig = "; ".join(f"{o['codigo'] + ' ' if o.get('codigo') else ''}{o['nome']}" for o in os_)
        cho = (p.get("regras") or {}).get("carga_origem_total")
        pe = f"{_n(p['percentual_equivalencia'])}%" if p.get("percentual_equivalencia") is not None else "—"
        motivo = _motivo(p).replace("|", "/")
        out.append(f"| {(p.get('disciplina_ppc_nome') or '—').replace('|', '/')} | {_h(ch)} | {orig.replace('|', '/')} | {_h(cho)} | {pe} | {p.get('grupo')} | {motivo} |")
    ha = lambda ps: sum(float((p.get('regras') or {}).get('ch_ppc') or p.get('ch_ppc') or 0) for p in ps)  # noqa: E731
    out += ["", "**Totais:**", "", f"- Grupo A: {len(A)} disciplina(s) ({_h(round(ha(A), 2))})", f"- Grupo B: {len(B)} disciplina(s)", f"- Grupo C: {len(C)} disciplina(s)", ""]

    # 9. Conclusão
    out += ["## 9. Conclusão e Encaminhamento", "",
            f"**Recomendação técnica:** {len(A)} disciplina(s) com aproveitamento recomendado, {len(C)} dependente(s) de avaliação e {len(B)} não recomendada(s), conforme critérios e regras institucionais.", "",
            "**Decisão final:** competência da coordenação do curso.", "",
            "**Observação:** análise automatizada de apoio; os grupos refletem as regras R1 a R4 aplicadas pelo sistema sobre as evidências dos documentos e do PPC.", "",
            "**Fontes:**", f"- PPC {caso.curso} Mackenzie, versão {caso.ppc_versao}", f"- Documentos do aluno: {arquivos}", ""]
    return "\n".join(out)


def analise_para_docx(md: str) -> bytes:
    """Converte o Markdown da análise (títulos, listas, tabela, negrito) em DOCX."""
    import re

    from docx import Document
    doc = Document()

    def run(par, texto):
        for i, parte in enumerate(re.split(r"\*\*", texto)):
            r = par.add_run(parte)
            r.bold = i % 2 == 1

    linhas, i = md.splitlines(), 0
    while i < len(linhas):
        l = linhas[i].rstrip()
        if l.startswith("|"):
            bloco = []
            while i < len(linhas) and linhas[i].startswith("|"):
                bloco.append([c.strip() for c in linhas[i].strip().strip("|").split("|")])
                i += 1
            bloco = [b for b in bloco if not set("".join(b)) <= set("-: ")]
            t = doc.add_table(rows=0, cols=len(bloco[0]))
            t.style = "Table Grid"
            for k, row in enumerate(bloco):
                cells = t.add_row().cells
                for c, v in zip(cells, row):
                    c.text = v
                    if k == 0:
                        for r in c.paragraphs[0].runs:
                            r.bold = True
            continue
        if l.startswith("### "):
            doc.add_heading(l[4:], 3)
        elif l.startswith("## "):
            doc.add_heading(l[3:], 2)
        elif l.startswith("# "):
            doc.add_heading(l[2:], 0)
        elif l.startswith("- "):
            run(doc.add_paragraph(style="List Bullet"), l[2:])
        elif l.strip():
            run(doc.add_paragraph(), l.strip())
        i += 1
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()
