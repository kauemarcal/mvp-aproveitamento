from config.settings import settings
from azure.identity import DefaultAzureCredential
from azure.ai.projects import AIProjectClient
import azure.ai.projects.models as m
print([n for n in dir(m) if n in ("PromptAgentDefinition", "FunctionTool", "AzureAISearchTool")])
c = AIProjectClient(endpoint=settings.azure_ai_project_endpoint, credential=DefaultAzureCredential())
try:
    print("agentes:", [a.name for a in c.agents.list()])
except Exception as e:
    print("ERRO", type(e).__name__, str(e)[:500])
