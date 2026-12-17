from azure.ai.documentintelligence import DocumentIntelligenceClient
from azure.ai.documentintelligence.models import DocumentContentFormat
from azure.identity import DefaultAzureCredential

from config.settings import settings


class LeitorDocumentIntelligence:
    """PDFs digitais/escaneados, DOCX e imagens -> markdown. .txt é lido direto."""
    def __init__(self):
        self.cli = DocumentIntelligenceClient(settings.azure_document_intelligence_endpoint, DefaultAzureCredential())

    def ler(self, nome: str, conteudo: bytes) -> str:
        if nome.lower().endswith(".txt"):
            return conteudo.decode("utf-8", errors="ignore")
        poller = self.cli.begin_analyze_document("prebuilt-layout", body=conteudo,
                                                 content_type="application/octet-stream",
                                                 output_content_format=DocumentContentFormat.MARKDOWN)
        return poller.result().content or ""
