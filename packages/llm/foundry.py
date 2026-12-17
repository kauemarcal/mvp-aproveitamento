"""Único ponto de acesso ao Foundry (isola mudanças de SDK)."""
from functools import lru_cache

from azure.ai.projects import AIProjectClient
from azure.identity import DefaultAzureCredential

from config.settings import settings


@lru_cache
def projeto() -> AIProjectClient:
    return AIProjectClient(endpoint=settings.azure_ai_project_endpoint, credential=DefaultAzureCredential())


def cliente_openai():
    return projeto().get_openai_client()


@lru_cache
def cliente_embeddings():
    """Embeddings não são expostos na rota do projeto; usa a rota do recurso (mesma identidade)."""
    from urllib.parse import urlparse

    from azure.identity import get_bearer_token_provider
    from openai import OpenAI
    host = urlparse(settings.azure_ai_project_endpoint).netloc
    return OpenAI(base_url=f"https://{host}/openai/v1/",
                  api_key=get_bearer_token_provider(DefaultAzureCredential(), "https://ai.azure.com/.default"))


def credencial_search():
    """Chave de administração, se configurada (opção temporária); senão a identidade do usuário/Managed Identity."""
    if settings.azure_search_admin_key:
        from azure.core.credentials import AzureKeyCredential
        return AzureKeyCredential(settings.azure_search_admin_key)
    return DefaultAzureCredential()
