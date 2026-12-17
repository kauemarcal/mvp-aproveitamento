from config.settings import settings
from azure.identity import DefaultAzureCredential
cred = DefaultAzureCredential()
from azure.search.documents.indexes import SearchIndexClient
try:
    ic = SearchIndexClient(settings.azure_search_endpoint, cred)
    print("indices:", [i.name for i in ic.list_indexes()])
    if settings.azure_search_index_ppc in [i.name for i in ic.list_indexes()]:
        ix = ic.get_index(settings.azure_search_index_ppc)
        print([(f.name, str(f.type)) for f in ix.fields])
except Exception as e:
    print("SEARCH ERRO", type(e).__name__, str(e)[:300])
from azure.ai.projects import AIProjectClient
try:
    oc = AIProjectClient(settings.azure_ai_project_endpoint, cred).get_openai_client()
    r = oc.responses.create(model=settings.azure_openai_deployment_comparador, input="Responda apenas: ok")
    print("chat:", r.output_text[:50])
except Exception as e:
    print("CHAT ERRO", type(e).__name__, str(e)[:300])
