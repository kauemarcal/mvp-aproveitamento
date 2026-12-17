"""Busca híbrida (texto + vetor + semantic ranker) no índice do PPC. Filtros fixados pelo backend."""
from azure.search.documents import SearchClient
from azure.search.documents.models import VectorizedQuery

from config.settings import settings
from packages.dominio.modelos import Chunk
from packages.llm.foundry import cliente_embeddings, credencial_search


def _esc(v: str) -> str:
    return v.replace("'", "''")


def fabrica_busca(ppc_versao: str, curso: str, k: int = 6):
    cli = SearchClient(settings.azure_search_endpoint, settings.azure_search_index_ppc, credencial_search())

    def buscar(consulta: str, tipo: str | None = None) -> list[Chunk]:
        emb = cliente_embeddings().embeddings.create(model=settings.azure_openai_deployment_embedding, input=consulta)
        filtro = f"ppc_versao eq '{_esc(ppc_versao)}' and curso eq '{_esc(curso)}'"
        if tipo:
            filtro += f" and tipo eq '{_esc(tipo)}'"
        rs = cli.search(search_text=consulta, filter=filtro, top=k, query_type="semantic",
                        semantic_configuration_name="padrao",
                        vector_queries=[VectorizedQuery(vector=emb.data[0].embedding, k_nearest_neighbors=k,
                                                        fields="embedding")])
        return [Chunk(chunk_id=r["id"], conteudo=r["conteudo"], tipo=r["tipo"], ppc_versao=r["ppc_versao"],
                      codigo=r.get("codigo"), nome=r.get("nome"), secao=r.get("secao"), pagina=r.get("pagina"),
                      ch_h_relogio=r.get("ch_h_relogio"), ch_h_aula=r.get("ch_h_aula"))
                for r in rs]
    return buscar
