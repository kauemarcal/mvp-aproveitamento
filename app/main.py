import logging

from fastapi import FastAPI

from app.api.rotas import router
from config.settings import carregar_regras, settings
from packages.dominio.modelos import Chunk
from persistencia.db import criar_sessionmaker
from workflow.orquestrador import Orquestrador
from workflow.servicos import ComparadorFake, ExtratorFake, LeitorFake


def _configurar_logs():
    log = logging.getLogger("aproveitamento")
    if not log.handlers:
        h = logging.StreamHandler()
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%H:%M:%S"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
        log.propagate = False


def criar_app(database_url: str | None = None, base_ppc: list[Chunk] | None = None) -> FastAPI:
    _configurar_logs()
    app = FastAPI(title="Aproveitamento de Estudos")
    app.state.sessionmaker = criar_sessionmaker(database_url or settings.database_url)
    regras = carregar_regras()

    def fabrica(sessao):
        if settings.modo_servicos == "azure":
            from conhecimento.busca import fabrica_busca
            from workflow.foundry import ComparadorFoundry, ExtratorFoundry
            from workflow.leitor_di import LeitorDocumentIntelligence
            return Orquestrador(sessao, LeitorDocumentIntelligence(), ExtratorFoundry(),
                                ComparadorFoundry(fabrica_busca), regras, settings.ppc_versao_ativa,
                                max_mb=settings.tamanho_max_arquivo_mb)
        return Orquestrador(sessao, LeitorFake(), ExtratorFake(), ComparadorFake(base_ppc or []),
                            regras, settings.ppc_versao_ativa, max_mb=settings.tamanho_max_arquivo_mb)

    app.state.fabrica_orquestrador = fabrica
    app.include_router(router)
    return app


app = criar_app()
