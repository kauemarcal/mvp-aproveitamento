"""Criação do índice do PPC no Azure AI Search (híbrido: texto + vetor + semantic ranker)."""
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration, SearchableField, SearchField, SearchFieldDataType, SemanticConfiguration,
    SemanticField, SemanticPrioritizedFields, SemanticSearch, SimpleField, VectorSearch, VectorSearchProfile)

from config.settings import settings
from packages.llm.foundry import credencial_search

DIMENSOES = 3072  # text-embedding-3-large


def definicao(nome: str):
    F = SearchFieldDataType
    campos = [
        SimpleField(name="id", type=F.String, key=True, filterable=True),
        SearchableField(name="conteudo", type=F.String, analyzer_name="pt-br.microsoft"),
        SearchField(name="embedding", type=F.Collection(F.Single), searchable=True,
                    vector_search_dimensions=DIMENSOES, vector_search_profile_name="perfil"),
        SimpleField(name="tipo", type=F.String, filterable=True, facetable=True),
        SimpleField(name="ppc_versao", type=F.String, filterable=True),
        SimpleField(name="curso", type=F.String, filterable=True),
        SearchableField(name="codigo", type=F.String, filterable=True),
        SearchableField(name="nome", type=F.String, filterable=True),
        SimpleField(name="secao", type=F.String, filterable=True),
        SimpleField(name="pagina", type=F.Int32, filterable=True),
        SimpleField(name="etapa", type=F.Int32, filterable=True),
        SimpleField(name="ch_h_relogio", type=F.Double, filterable=True),
        SimpleField(name="ch_h_aula", type=F.Double, filterable=True),
        SimpleField(name="fonte", type=F.String, filterable=True),
    ]
    return SearchIndexClient, dict(
        name=nome, fields=campos,
        vector_search=VectorSearch(algorithms=[HnswAlgorithmConfiguration(name="hnsw")],
                                   profiles=[VectorSearchProfile(name="perfil", algorithm_configuration_name="hnsw")]),
        semantic_search=SemanticSearch(configurations=[SemanticConfiguration(
            name="padrao", prioritized_fields=SemanticPrioritizedFields(
                title_field=SemanticField(field_name="nome"), content_fields=[SemanticField(field_name="conteudo")]))]))


def criar_indice(recriar: bool = False):
    from azure.search.documents.indexes.models import SearchIndex
    cli = SearchIndexClient(settings.azure_search_endpoint, credencial_search())
    _, kw = definicao(settings.azure_search_index_ppc)
    if recriar:
        try:
            cli.delete_index(settings.azure_search_index_ppc)
        except Exception:  # noqa: BLE001
            pass
    cli.create_or_update_index(SearchIndex(**kw))
