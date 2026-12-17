"""Chunking por estrutura + embeddings + upload no índice.
Uso: python -m conhecimento.ingestao_ppc pedagogia [--recriar]"""
import hashlib
import json
import re
import sys
from pathlib import Path

from azure.search.documents import SearchClient

from config.settings import settings
from conhecimento.indice import criar_indice
from packages.dominio.modelos import Chunk
from packages.llm.foundry import cliente_embeddings, credencial_search

MAX_CHARS = 3500


def cid(*partes) -> str:
    return hashlib.sha1("|".join(map(str, partes)).encode()).hexdigest()[:20]


def dividir(texto: str, max_chars: int = MAX_CHARS) -> list[str]:
    """Divide por parágrafos sem passar de max_chars."""
    out, atual = [], ""
    for par in re.split(r"\n\s*\n", texto):
        while len(par) > max_chars:  # parágrafo gigante: corta em linhas
            corte = par.rfind("\n", 0, max_chars)
            corte = corte if corte > 0 else max_chars
            par_a, par = par[:corte], par[corte:].lstrip("\n")
            if atual:
                out.append(atual); atual = ""
            out.append(par_a)
        if len(atual) + len(par) + 2 > max_chars and atual:
            out.append(atual); atual = ""
        atual = f"{atual}\n\n{par}" if atual else par
    if atual.strip():
        out.append(atual)
    return [o.strip() for o in out if o.strip()]


def por_secao(md: str) -> list[tuple[str, str]]:
    partes = re.split(r"(?m)^(#{2,3} .+)$", md)
    out = [("", partes[0])] if partes[0].strip() else []
    for i in range(1, len(partes), 2):
        out.append((partes[i].lstrip("# ").strip(), partes[i + 1]))
    return out


def chunks_do_curso(raiz: Path) -> list[Chunk]:
    man = json.loads((raiz / "manifesto.json").read_text(encoding="utf-8"))
    versao, curso = man["ppc_versao"], man["curso"]
    out: list[Chunk] = []
    for doc in man["documentos"]:
        texto = (raiz / doc["caminho"]).read_text(encoding="utf-8")
        base = dict(ppc_versao=versao)
        if doc["tipo"] == "disciplina":
            for i, parte in enumerate(dividir(texto)):
                out.append(Chunk(chunk_id=cid(doc["caminho"], i), tipo="disciplina", codigo=doc.get("codigo"), nome=doc["nome"],
                                 secao=f"etapa {doc['etapa']}", conteudo=parte, **base))
            continue
        if doc["caminho"].endswith("resolucao-cepe-017-2025.md"):  # por página, agrupando
            paginas = re.split(r"--- pág (\d+) ---\n", texto)
            buf, pg0 = "", None
            for k in range(1, len(paginas), 2):
                n, corpo = int(paginas[k]), paginas[k + 1].strip()
                if pg0 is None:
                    pg0 = n
                if len(buf) + len(corpo) > MAX_CHARS and buf:
                    out.append(Chunk(chunk_id=cid(doc["caminho"], pg0), tipo="geral", secao="Resolução CEPE 017/2025",
                                     pagina=pg0, conteudo=f"[Resolução CEPE 017/2025, pág. {pg0}-{n - 1}]\n{buf}", **base))
                    buf, pg0 = "", n
                buf += ("\n" if buf else "") + corpo
                for sub in (dividir(buf) if len(buf) > MAX_CHARS * 2 else []):  # página gigante
                    out.append(Chunk(chunk_id=cid(doc["caminho"], pg0, sub[:30]), tipo="geral", secao="Resolução CEPE 017/2025",
                                     pagina=pg0, conteudo=sub, **base)); buf = ""
            if buf.strip():
                out.append(Chunk(chunk_id=cid(doc["caminho"], pg0), tipo="geral", secao="Resolução CEPE 017/2025",
                                 pagina=pg0, conteudo=f"[Resolução CEPE 017/2025, a partir da pág. {pg0}]\n{buf}", **base))
            continue
        for secao, corpo in por_secao(texto):
            for i, parte in enumerate(dividir(corpo)):
                out.append(Chunk(chunk_id=cid(doc["caminho"], secao, i), tipo=doc["tipo"], secao=secao or Path(doc["caminho"]).stem,
                                 conteudo=f"[{secao or Path(doc['caminho']).stem}]\n{parte}", **base))
    return out


def ingerir(raiz: Path, recriar: bool = False):
    man = json.loads((raiz / "manifesto.json").read_text(encoding="utf-8"))
    meta = {d["nome"]: d for d in man["documentos"] if d["tipo"] == "disciplina"}
    chunks = chunks_do_curso(raiz)
    print(f"{len(chunks)} chunks")
    criar_indice(recriar)
    oc, docs = cliente_embeddings(), []
    for i in range(0, len(chunks), 16):
        lote = chunks[i:i + 16]
        emb = oc.embeddings.create(model=settings.azure_openai_deployment_embedding, input=[c.conteudo for c in lote])
        for c, e in zip(lote, emb.data):
            m = meta.get(c.nome or "", {})
            docs.append({"id": c.chunk_id, "conteudo": c.conteudo, "embedding": e.embedding, "tipo": c.tipo,
                         "ppc_versao": c.ppc_versao, "curso": man["curso"], "codigo": c.codigo, "nome": c.nome,
                         "secao": c.secao, "pagina": c.pagina, "etapa": m.get("etapa"),
                         "ch_h_relogio": m.get("ch_h_relogio"), "ch_h_aula": m.get("ch_h_aula"), "fonte": "ppc"})
    cli = SearchClient(settings.azure_search_endpoint, settings.azure_search_index_ppc, credencial_search())
    # remove versão/curso anteriores iguais para evitar lixo em reingestão
    for i in range(0, len(docs), 100):
        r = cli.merge_or_upload_documents(docs[i:i + 100])
        assert all(x.succeeded for x in r), [x.error_message for x in r if not x.succeeded][:2]
    print(f"{len(docs)} documentos indexados em '{settings.azure_search_index_ppc}'")


if __name__ == "__main__":
    ingerir(Path(sys.argv[1]), "--recriar" in sys.argv)
