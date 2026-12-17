from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from packages.dominio.modelos import Decisao
from persistencia.db import AuditoriaDB, CasoDB
from workflow.estados import Estado
from workflow.etapas.analise import analise_para_docx
from workflow.etapas.relatorio import gerar_docx, gerar_markdown
from workflow.orquestrador import ErroValidacao, Orquestrador
from workflow.progresso import progresso

router = APIRouter()


def orq(request: Request):
    sessao = request.app.state.sessionmaker()
    try:
        yield request.app.state.fabrica_orquestrador(sessao)
    finally:
        sessao.close()


def usuario(x_usuario: str = Header(default="coordenador-dev")) -> str:
    return x_usuario  # MVP; trocar por identidade do Entra ID


def _caso(o: Orquestrador, caso_id: str) -> CasoDB:
    c = o.s.get(CasoDB, caso_id)
    if not c:
        raise HTTPException(404, "caso não encontrado")
    return c


def _processar_em_segundo_plano(app, caso_id: str, arquivos: dict[str, bytes], por: str):
    sessao = app.state.sessionmaker()  # sessão própria da thread de trabalho
    try:
        o = app.state.fabrica_orquestrador(sessao)
        o.processar(sessao.get(CasoDB, caso_id), arquivos, por)
    finally:
        sessao.close()


@router.post("/casos", status_code=202)
async def criar(request: Request, tarefas: BackgroundTasks, nome: str = Form(...), ra: str = Form(...),
                curso: str = Form(...), arquivos: list[UploadFile] = File(...),
                o: Orquestrador = Depends(orq), por: str = Depends(usuario)):
    """Cria o caso e processa em segundo plano. Acompanhe por GET /casos/{id}/progresso."""
    conteudo = {a.filename: await a.read() for a in arquivos}
    try:
        caso = o.criar_caso(nome, ra, curso, conteudo, por)
    except ErroValidacao as e:
        raise HTTPException(422, str(e))
    tarefas.add_task(_processar_em_segundo_plano, request.app, caso.id, conteudo, por)
    return {"caso_id": caso.id, "estado": caso.estado}


@router.get("/casos/{caso_id}/progresso")
def progresso_do_caso(caso_id: str, desde: int = 0):
    """Eventos de progresso em tempo real (não consulta o banco)."""
    p = progresso.obter(caso_id, desde)
    if p is None:
        raise HTTPException(404, "sem progresso para este caso (a API foi reiniciada?)")
    return p


@router.get("/casos/{caso_id}")
def estado(caso_id: str, o: Orquestrador = Depends(orq)):
    c = _caso(o, caso_id)
    erro = None
    if c.estado == Estado.FALHA:
        ev = o.s.query(AuditoriaDB).filter_by(caso_id=c.id).order_by(AuditoriaDB.pk.desc()).first()
        erro = (ev.detalhes if ev else None)
    return {"erro": erro, "id": c.id, "nome": c.nome, "ra_mascarado": c.ra_mascarado, "curso": c.curso, "ppc_versao": c.ppc_versao,
            "estado": c.estado, "pendencias": c.pendencias, "disciplinas": c.disciplinas}


@router.get("/casos/{caso_id}/propostas")
def propostas(caso_id: str, o: Orquestrador = Depends(orq)):
    return _caso(o, caso_id).propostas


@router.get("/casos/{caso_id}/analise")
def analise(caso_id: str, o: Orquestrador = Depends(orq)):
    """Texto da análise técnica (Markdown), saída principal do sistema."""
    c = _caso(o, caso_id)
    return {"analise": c.analise, "estado": c.estado}


@router.get("/casos/{caso_id}/analise.docx")
def analise_docx(caso_id: str, o: Orquestrador = Depends(orq)):
    c = _caso(o, caso_id)
    if not c.analise:
        raise HTTPException(409, "análise ainda não disponível")
    return Response(analise_para_docx(c.analise),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


class DecisaoIn(BaseModel):
    item_id: str
    acao: Literal["aceitar", "alterar", "rejeitar"]
    status_final: str
    justificativa: str | None = None


@router.post("/casos/{caso_id}/decisoes")
def decidir(caso_id: str, itens: list[DecisaoIn], o: Orquestrador = Depends(orq),
            por: str = Depends(usuario)):
    c = _caso(o, caso_id)
    agora = datetime.now(UTC)
    try:
        o.registrar_decisoes(c, [Decisao(**i.model_dump(), decidido_por=por, decidido_em=agora) for i in itens])
    except ErroValidacao as e:
        raise HTTPException(409, str(e))
    return {"estado": c.estado}


@router.post("/casos/{caso_id}/relatorio")
def relatorio(caso_id: str, o: Orquestrador = Depends(orq), por: str = Depends(usuario)):
    c = _caso(o, caso_id)
    if c.estado not in (Estado.RELATORIO, Estado.CONCLUIDO):
        raise HTTPException(409, "caso ainda não decidido")
    if c.estado == Estado.RELATORIO:
        o.concluir(c, por)
    return {"markdown": gerar_markdown(c, o.decisoes_finais(c.id)), "estado": c.estado}


@router.get("/casos/{caso_id}/relatorio.docx")
def baixar(caso_id: str, o: Orquestrador = Depends(orq)):
    c = _caso(o, caso_id)
    if c.estado != Estado.CONCLUIDO:
        raise HTTPException(409, "relatório ainda não gerado")
    return Response(gerar_docx(c, o.decisoes_finais(c.id)),
                    media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


@router.get("/casos/{caso_id}/auditoria")
def auditoria(caso_id: str, o: Orquestrador = Depends(orq)):
    _caso(o, caso_id)
    rows = o.s.query(AuditoriaDB).filter_by(caso_id=caso_id).order_by(AuditoriaDB.pk)
    return [{"evento": r.evento, "por": r.por, "em": r.em.isoformat(), "detalhes": r.detalhes} for r in rows]
