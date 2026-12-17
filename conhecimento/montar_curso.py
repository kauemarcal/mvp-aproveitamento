"""Monta a pasta de conhecimento de um curso (ex.: pedagogia/) a partir dos arquivos oficiais do PPC.

Uso: python -m conhecimento.montar_curso ppc/_PEDAGOGIA pedagogia "Pedagogia" 2025-2

Saída:
  <destino>/ppc-<curso>.md            documento do PPC (visão geral + matriz + regras + índice)
  <destino>/curso/*.md                 documentos de nível de curso (resolução, matriz, equivalências, regras)
  <destino>/disciplinas/<etapa>/<slug>/disciplina.md + plano-de-ensino.pdf + meta.json
  <destino>/manifesto.json             índice para a ingestão (conhecimento/ingestao_ppc.py)
"""
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

from pypdf import PdfReader

SEMANAS = 19          # semestre letivo (matriz)
MIN_AULA = 50         # duração da aula (min)
CAB_EMENTARIO = re.compile(r"Lamartine Gaspar.*?\n\s*Diretor\s+Coordenador\s*", re.S)
CAB_PLANO = re.compile(r"Plano de Ensino gerado no dia[^\n]*\n")
MARCA_PAG = re.compile(r"--- pág (\d+) ---\n")


def texto_pdf(caminho: Path, marcar_paginas: bool = False) -> str:
    pgs = [(p.extract_text() or "") for p in PdfReader(str(caminho)).pages]
    return "\n".join((f"--- pág {i + 1} ---\n{t}" if marcar_paginas else t) for i, t in enumerate(pgs))


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().upper()
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


def slug(s: str) -> str:
    return norm(s).lower().replace(" ", "-")[:80]


def limpo(s: str) -> str:
    s = MARCA_PAG.sub("", s)
    s = CAB_EMENTARIO.sub("", s)
    s = CAB_PLANO.sub("", s)
    return re.sub(r"[ \t]+\n", "\n", re.sub(r"\n{3,}", "\n\n", s)).strip()


def ch_semestral(h_aula_semanal: int) -> tuple[float, float]:
    ha = h_aula_semanal * SEMANAS
    return ha, round(ha * MIN_AULA / 60, 2)


# ---------- ementário (apêndice A do PPC)
def parse_ementario(txt: str) -> list[dict]:
    blocos = re.split(r"IDENTIFICAÇÃO\s*\n", MARCA_PAG.sub("", txt))[1:]
    out = []
    for b in blocos:
        m = re.search(r"Componente Curricular\s+(.+?)\s*\nNúcleo Temático\s+(\S+)", b, re.S)
        if not m:
            continue
        et = re.search(r"Etapa\s+(\d+)\s+CH Ensino\s+(\d+)\s*h/aula", b)
        ext = re.search(r"CH Extensão \(%\)\s*([\d,\.]+)", b)
        eixo = re.search(r"Eixo\s+(.+)", b)
        proj = re.search(r"Projetual\s+(\S+)", b)
        ementa = re.search(r"EMENTA\s*\n(.+?)(?=\nREFERÊNCIAS BIBLIOGRÁFICAS|\Z)", b, re.S)
        bib = re.search(r"REFERÊNCIAS BIBLIOGRÁFICAS\s*\n(.+)", b, re.S)
        out.append({
            "nome": re.sub(r"\s+", " ", m.group(1)).strip(), "nucleo": m.group(2),
            "etapa": int(et.group(1)) if et else None, "ch_ensino_h_aula_semanal": int(et.group(2)) if et else None,
            "ch_extensao_pct": ext.group(1) if ext else None, "eixo": eixo.group(1).strip() if eixo else None,
            "projetual": proj.group(1) if proj else None,
            "ementa": limpo(ementa.group(1)) if ementa else None,
            "bibliografia": limpo(bib.group(1)) if bib else None,
        })
    return out


# ---------- plano de ensino (2026/1)
def parse_plano(txt: str) -> dict:
    t = CAB_PLANO.sub("", MARCA_PAG.sub("", txt))
    cc = re.search(r"Componente Curricular \(CC\):\s*(\S+)?\s*-\s*(.+?)\s*\nNúcleo", t, re.S)
    cont = re.search(r"CONTEÚDO PROGRAMÁTICO\s*\n(.+?)(?=\nCRITÉRIO DE AVALIAÇÃO)", t, re.S)
    bas = re.search(r"REFERÊNCIAS BIBLIOGRÁFICAS\s*\n(.+?)(?=\nODS indicados|\Z)", t, re.S)
    ementa = re.search(r"\nEMENTA\s*\n(.*?)(?=\nCONTEÚDO PROGRAMÁTICO|\Z)", t, re.S)
    ementa_txt = re.sub(r"METODOLOGIAS EMPREGADAS", "", ementa.group(1)).strip() if ementa else None
    return {
        "codigo": (cc.group(1) or None) if cc else None,
        "nome": re.sub(r"\s+", " ", cc.group(2)).strip() if cc else None,
        "conteudo_programatico": limpo(cont.group(1)) if cont else None,
        "bibliografia": limpo(bas.group(1)) if bas else None,
        "ementa": limpo(ementa_txt) if ementa_txt else None,
        "hc": sorted(set(re.findall(r"\bHC\d{2}\b", t))),
        "ods": sorted(set(re.findall(r"\bODS\d+\b", t))),
        "gerado_em": (re.search(r"gerado no dia (\S+)", MARCA_PAG.sub("", txt)) or [None, None])[1],
    }


def ch_fixa_matriz(matriz: str, nome: str) -> str | None:
    """Componentes sem CH semanal (estágio, projeto integrador): lê '(NN h/r)' da linha da matriz."""
    achados = re.findall(re.escape(nome) + r"[^\n]*?(\d+)\s*\(h/r\)", matriz.replace("\n", " ") if False else matriz)
    return achados[0] if achados else None


def componentes_sem_ementa(matriz: str) -> list[dict]:
    """Estágios e projetos integradores: só existem na matriz (CH fixa em h/r), sem ementa nos arquivos."""
    t = re.sub(r"\s+", " ", matriz)
    out = []
    for nome, pat in (("ESTÁGIO SUPERVISIONADO", r"ECS ORIENT ESTÁGIO (\d+) ESTÁGIO SUPERVISIONADO ([IVX]+) 0 (\d+) \(h/r\)"),
                      ("PROJETO INTEGRADOR DE EXTENSÃO", r"AAE OUTRAS ORIENT\. (\d+) PROJETO INTEGRADOR DE EXTENSÃO ([IVX]+) 0 (\d+) \(h/r\)")):
        for et, num, ch in re.findall(pat, t):
            out.append({"nome": f"{nome} {num}", "etapa": int(et), "ch_h_relogio": float(ch)})
    return sorted(out, key=lambda x: (x["etapa"], x["nome"]))


def equivalencias_do(nome: str, linhas: list[str]) -> list[str]:
    n = norm(nome)
    return [l for l in linhas if n in norm(l)]


def md_disciplina(d: dict, curso: str, ppc_versao: str) -> str:
    L = [f"# {d['nome']}", "",
         f"- **Curso:** {curso}", f"- **Versão do PPC:** {ppc_versao}",
         f"- **Código do componente:** {d.get('codigo') or 'não identificado'}",
         f"- **Etapa:** {d['etapa']}", f"- **Núcleo temático:** {d['nucleo']}  |  **Eixo:** {d['eixo']}  |  **Projetual:** {d['projetual']}",
         f"- **CH semanal:** {d['ch_ensino_h_aula_semanal']} h/aula",
         f"- **CH semestral:** {d['ch_semestral_h_aula']} h/aula = **{d['ch_semestral_h_relogio']} h/relógio** "
         f"({SEMANAS} semanas, aula de {MIN_AULA} min)",
         f"- **CH de extensão:** {d['ch_extensao_pct']}%"]
    if d.get("ch_fonte"):
        L.append(f"- **Fonte da CH:** {d['ch_fonte']}")
    L += ["", "## Ementa (Apêndice A do PPC)", "", d["ementa"] or "_não localizada_", ""]
    if d.get("ementa_plano_difere"):
        L += ["### Ementa no plano de ensino 2026/1 (difere do Apêndice A)", "", d["ementa_plano"], ""]
    L += ["## Conteúdo programático (plano de ensino)", "", d.get("conteudo_programatico") or "_sem plano de ensino disponível_", "",
          "## Referências bibliográficas", "", d.get("bibliografia") or "_não localizadas_", ""]
    if d.get("hc"):
        L += ["## Habilidades e competências / ODS", "", f"HC: {', '.join(d['hc'])}", f"ODS: {', '.join(d['ods'])}", ""]
    L += ["## Equivalência com a matriz anterior (tabela do PPC, texto bruto)", ""]
    L += [f"- {l}" for l in d["equivalencias"]] or ["_sem linha correspondente na tabela de equivalências_"]
    L += ["", "## Arquivos de origem", ""] + [f"- {a}" for a in d["arquivos"]]
    return "\n".join(L) + "\n"


def montar(origem: Path, destino: Path, curso: str, ppc_versao: str):
    docs = origem / "_PPC" / "_DOCS TEXTO PPC"
    resolucao = next((origem / "_PPC").glob("*.pdf"))
    destino.mkdir(exist_ok=True)
    (destino / "curso").mkdir(exist_ok=True)

    ementario, vistos, anomalias = [], set(), []
    for e in parse_ementario(texto_pdf(docs / "CEFT_LIC_PEDAGOGIA_Ementario.pdf")):
        if (norm(e["nome"]), e["etapa"]) in vistos:
            anomalias.append(f"bloco duplicado no ementário (ignorado): {e['nome']} (etapa {e['etapa']})")
            continue
        vistos.add((norm(e["nome"]), e["etapa"]))
        ementario.append(e)
    matriz = texto_pdf(docs / "CEFT_LIC_PEDAGOGIA_MATRIZ CURRICULAR.pdf")
    equiv_txt = texto_pdf(docs / "CEFT_LIC_PEDAGOGIA_Equivalencias.pdf")
    equiv_linhas = [re.sub(r"\s+", " ", l).strip() for l in equiv_txt.splitlines()
                    if re.match(r"\s*\d+\s+(\S+\s+)?[A-ZÀ-Ú]", l)]

    planos = {}
    for f in sorted((origem / "_PLANOS DE ENSINO").rglob("*.pdf")):
        p = parse_plano(texto_pdf(f))
        p["pdf"] = f
        planos[norm(p["nome"] or f.stem.split(" - ")[-1])] = p
    usados = set()

    disciplinas = []
    for e in ementario:
        d = dict(e)
        pl = planos.get(norm(d["nome"]))
        if pl:
            usados.add(norm(d["nome"]))
            d.update({k: pl[k] for k in ("codigo", "conteudo_programatico", "hc", "ods")})
            d["bibliografia"] = pl["bibliografia"] or d["bibliografia"]
            if pl["ementa"] and norm(pl["ementa"]) != norm(d["ementa"] or ""):
                d["ementa_plano"], d["ementa_plano_difere"] = pl["ementa"], True
        else:
            anomalias.append(f"sem plano de ensino: {d['nome']}")
        h = d["ch_ensino_h_aula_semanal"]
        if h:
            d["ch_semestral_h_aula"], d["ch_semestral_h_relogio"] = ch_semestral(h)
            d["ch_fonte"] = "CH semanal x 19 semanas (confere com a matriz curricular)"
        else:  # estágio / projeto integrador: CH fixa em horas-relógio na matriz
            fixa = ch_fixa_matriz(matriz, d["nome"])
            d["ch_semestral_h_aula"], d["ch_semestral_h_relogio"] = None, float(fixa) if fixa else None
            d["ch_fonte"] = "matriz curricular (CH fixa em horas-relógio)" if fixa else None
            if not fixa:
                anomalias.append(f"CH não determinada: {d['nome']}")
        d["equivalencias"] = equivalencias_do(d["nome"], equiv_linhas)
        if not d.get("codigo"):
            cods = [c for l in d["equivalencias"] for c in re.findall(r"\b[A-Z]{4}\d{5}\b", l)]
            d["codigo"] = cods[0] if cods else None
            if cods:
                d["codigo_fonte"] = "tabela de equivalências (plano de ensino sem código)"
        d["arquivos"] = ["Ementário (Apêndice A do PPC)", "Matriz curricular"] + (
            [f"Plano de ensino 2026/1: {pl['pdf'].name}"] if pl else [])
        d["slug"] = slug(d["nome"])
        d["pdf"] = pl["pdf"] if pl else None
        disciplinas.append(d)
    anomalias += [f"plano sem correspondência no ementário: {k}" for k in planos if k not in usados]

    manifesto = []
    for d in disciplinas:
        pasta = destino / "disciplinas" / f"etapa-{d['etapa']}" / d["slug"]
        pasta.mkdir(parents=True, exist_ok=True)
        (pasta / "disciplina.md").write_text(md_disciplina(d, curso, ppc_versao), encoding="utf-8")
        if d["pdf"]:
            shutil.copy2(d["pdf"], pasta / "plano-de-ensino.pdf")
        for k in ("codigo", "hc", "ods"):
            d.setdefault(k, None)
        meta = {k: v for k, v in d.items() if k not in ("pdf", "bibliografia", "conteudo_programatico", "ementa", "ementa_plano", "equivalencias")}
        (pasta / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        manifesto.append({"tipo": "disciplina", "caminho": str(pasta.relative_to(destino) / "disciplina.md").replace("\\", "/"),
                          "nome": d["nome"], "codigo": d.get("codigo"), "etapa": d["etapa"],
                          "ch_h_relogio": d["ch_semestral_h_relogio"], "ch_h_aula": d["ch_semestral_h_aula"]})

    # documentos de nível de curso
    cab = f"> Curso: {curso} · Versão do PPC: {ppc_versao}\n\n"
    (destino / "curso" / "resolucao-cepe-017-2025.md").write_text(
        f"# Resolução CEPE nº 017/2025 – Atualização do PPC do Curso de Licenciatura em {curso}\n\n{cab}"
        f"Texto integral extraído do PDF assinado, com marcação de página (`--- pág N ---`).\n\n{texto_pdf(resolucao, True)}",
        encoding="utf-8")
    (destino / "curso" / "matriz-curricular.md").write_text(
        f"# Matriz curricular – {curso}\n\n{cab}"
        "Texto bruto da matriz (colunas achatadas pela extração). Para CH por componente, use o documento de cada disciplina.\n"
        f"Unidades: h/a = hora-aula (50 min); h/r = hora-relógio.\n\n```\n{matriz}\n```\n", encoding="utf-8")
    (destino / "curso" / "equivalencias.md").write_text(
        f"# Tabela de equivalências (nova matriz × matriz anterior) – {curso}\n\n{cab}```\n{equiv_txt}\n```\n", encoding="utf-8")
    (destino / "curso" / "regras-aproveitamento.md").write_text(REGRAS.format(curso=curso, versao=ppc_versao), encoding="utf-8")

    por_etapa: dict[int, list] = {}
    for d in disciplinas:
        por_etapa.setdefault(d["etapa"], []).append(d)
    ppc = [f"# PPC – Licenciatura em {curso} (Presencial)", "",
           f"> Versão: {ppc_versao} · Documento gerado automaticamente por `conhecimento/montar_curso.py` a partir dos arquivos oficiais. "
           "Em caso de divergência, vale o PDF assinado da Resolução CEPE 017/2025.", "",
           "## Dados do curso", "",
           "- Unidade: CEFT · Código: HG0440026 · Modalidade: Presencial · Grau: Licenciatura",
           f"- Semestre letivo: {SEMANAS} semanas · Aula: {MIN_AULA} minutos",
           "- CH mínima (DCN): 3.200 h · CH total da matriz: 3.238,33 h/relógio · CH de extensão: 340 h (mínimo 320 h)",
           "  (valores lidos da matriz curricular; conferir antes de usar como limite de 2/3)", "",
           "## Como o agente deve usar esta base", "",
           "1. A disciplina Mackenzie é a unidade de comparação: cada pasta em `disciplinas/` traz identificação, CH, ementa, "
           "conteúdo programático, bibliografia e equivalências.",
           "2. Este PPC não trata de aproveitamento de estudos de outra IES; as regras estão no prompt do agente. Ver `curso/regras-aproveitamento.md`.",
           "3. CH em hora-aula (h/a) e hora-relógio (h/r) diferem (h/r = h/a × 50/60). Comparar em h/r.", "",
           "## Documentos de curso", "",
           "- `curso/resolucao-cepe-017-2025.md` – texto integral do PPC", "- `curso/matriz-curricular.md`",
           "- `curso/equivalencias.md`", "- `curso/regras-aproveitamento.md`", "", "## Componentes por etapa", ""]
    for et in sorted(por_etapa):
        ppc += [f"### Etapa {et}", "", "| Componente | Código | Núcleo | CH h/a | CH h/r | Extensão | Documento |", "|---|---|---|---|---|---|---|"]
        for d in por_etapa[et]:
            ppc.append(f"| {d['nome']} | {d.get('codigo') or '-'} | {d['nucleo']} | {d['ch_semestral_h_aula'] or '-'} | "
                       f"{d['ch_semestral_h_relogio'] or '-'} | {d['ch_extensao_pct']}% | `disciplinas/etapa-{et}/{d['slug']}/disciplina.md` |")
        ppc.append("")
    (destino / f"ppc-{slug(curso)}.md").write_text("\n".join(ppc), encoding="utf-8")

    extras = componentes_sem_ementa(matriz)
    if extras:
        ppc += ["## Componentes sem ementa nos arquivos (somente matriz)", "",
                "Estágios e projetos integradores constam da matriz com CH fixa em horas-relógio, mas **não há ementa nem plano de ensino** "
                "nos arquivos fornecidos. Sem conteúdo programático comparável, o agente deve classificar como avaliação humana.", "",
                "| Componente | Etapa | CH h/r |", "|---|---|---|"]
        ppc += [f"| {x['nome']} | {x['etapa']} | {x['ch_h_relogio']:g} |" for x in extras]
        (destino / f"ppc-{slug(curso)}.md").write_text("\n".join(ppc) + "\n", encoding="utf-8")
    manifesto += [{"tipo": "geral", "caminho": f"ppc-{slug(curso)}.md", "componentes_sem_ementa": extras},
                  {"tipo": "regra_aproveitamento", "caminho": "curso/regras-aproveitamento.md"},
                  {"tipo": "matriz", "caminho": "curso/matriz-curricular.md"},
                  {"tipo": "matriz", "caminho": "curso/equivalencias.md"},
                  {"tipo": "geral", "caminho": "curso/resolucao-cepe-017-2025.md"}]
    (destino / "manifesto.json").write_text(json.dumps(
        {"curso": curso, "ppc_versao": ppc_versao, "fonte": str(origem), "documentos": manifesto, "anomalias": anomalias},
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(disciplinas)} disciplinas; {sum(1 for d in disciplinas if d['pdf'])} com plano de ensino")
    for a in anomalias:
        print("ANOMALIA:", a.encode("ascii", "replace").decode())


REGRAS = """# Regras de aproveitamento e integralização – {curso}

> Curso: {curso} · Versão do PPC: {versao}

## 1. Onde ficam as regras de aproveitamento

O PPC **não trata de aproveitamento de estudos** de outra instituição. As regras de aproveitamento (R1 a R5: carga horária
comprovada, carga de origem >= Mackenzie, limite de 10 anos, limite de 2/3, critérios eliminatórios e grupos A/B/C) estão
**definidas no prompt do agente** e são a referência normativa para essa análise. Não as atribua ao PPC.
O PPC fornece a **matriz atual**, as ementas, as cargas horárias e as equivalências entre matrizes.

## 2. O que o PPC diz, e que o agente pode citar

### 2.1 Integralização fora da matriz (PPC, item 6.7.5, Quadro 8)
Modalidades de aproveitamento como componente eletivo: componente de curso diverso; componente de Programa de
Pós-Graduação; cursos de curta duração (verão/inverno); componente cursado em mobilidade acadêmica, "desde que não sujeita a
equivalência com componente curricular do curso".

### 2.1b Ingresso por transferência externa (PPC, item 6.5)
O PPC remete outros processos de ingresso, como transferência externa e portadores de diploma, a **edital específico**.
O PPC não detalha critérios de aproveitamento nesses casos.

### 2.2 Critério de aprovação (planos de ensino 2026/1, conforme o Regulamento Acadêmico de Graduação)
Aprovação exige frequência mínima de 75% e Média Final (MF) >= 6. Nota mínima de referência: 6,0.

### 2.3 Tabela de equivalências
Equivalência entre componentes da nova matriz e da matriz anterior do próprio curso: ver `equivalencias.md`.
Vale para migração de matriz interna, **não** para instituição externa.

### 2.4 Unidades de carga horária
Semestre de 19 semanas, aula de 50 min. CH em h/a (hora-aula) e h/r (hora-relógio = h/a x 50/60).
Ex.: 4 h/aula semanais = 76 h/a = 63,33 h/r. Históricos de outras IES costumam informar horas-relógio; **a comparação da R2 é feita em h/r**
(carga em hora-relógio da disciplina Mackenzie); a matriz traz as duas unidades.

### 2.5 Limite de 2/3 (R4 do prompt)
Base: CH total da matriz em h/r (3.238,33 h segundo o cabeçalho da matriz). Limite = 2/3 desse total.
"""

if __name__ == "__main__":
    o, d, c, v = sys.argv[1:5]
    montar(Path(o), Path(d), c, v)
