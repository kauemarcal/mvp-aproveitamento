from pathlib import Path

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    modo_servicos: str = "fake"  # fake | azure
    database_url: str = "sqlite:///./dev.db"
    ppc_versao_ativa: str = "2026-r1"
    azure_ai_project_endpoint: str = ""
    agente_extrator_id: str = ""
    agente_comparador_id: str = ""
    azure_openai_deployment_extrator: str = ""
    azure_openai_deployment_comparador: str = ""
    azure_openai_deployment_embedding: str = ""
    azure_search_endpoint: str = ""
    azure_search_index_ppc: str = "ppc"
    azure_search_admin_key: str = ""  # opcional; só para a ingestão inicial. Em produção: Managed Identity
    azure_document_intelligence_endpoint: str = ""
    azure_storage_account_url: str = ""
    tamanho_max_arquivo_mb: int = 20
    agente_max_rodadas: int = 300
    comparador_tamanho_lote: int = 10   # disciplinas por lote do comparador (lotes rodam em paralelo)
    comparador_paralelismo: int = 3
    extrator_blocos: int = 3            # extração em blocos paralelos (após listar as disciplinas)
    extrator_min_para_dividir: int = 12  # abaixo disso, extração em uma única chamada
    esforco_raciocinio_extrator: str = "low"      # transcrição: não precisa de raciocínio longo
    esforco_raciocinio_comparador: str | None = "low"  # None = padrão do modelo
    cosmos_endpoint: str = ""
    cosmos_habilitado: bool = False   # MVP: persistência só em memória
    blob_habilitado: bool = False     # MVP: arquivos só em memória
    agente_extrator_nome: str = "extrator-aproveitamento"
    agente_comparador_nome: str = "comparador-aproveitamento"


class Regras(BaseSettings):
    carga_horaria_minima_pct: float = 75
    nota_minima: float = 6.0
    confianca_minima: float = 0.6


def carregar_regras(caminho: str | Path = "config/regras.yaml") -> Regras:
    return Regras(**yaml.safe_load(Path(caminho).read_text(encoding="utf-8")))


settings = Settings()
