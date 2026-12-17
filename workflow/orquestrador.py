"""Máquina de estados do caso: o backend conduz; agentes só executam etapas de linguagem."""
import logging
import re
import time
import uuid
from datetime import datetime

from sqlalchemy.orm import Session

from config.settings import Regras
from packages.dominio.modelos import GRUPO_PARA_STATUS, ContextoCaso, Decisao, DisciplinaOrigem, DisciplinaPPC, ItemProposta
from packages.regras.regras import avaliar_item
from persistencia.db import AuditoriaDB, CasoDB, DecisaoDB
from workflow.estados import Estado, validar_transicao
from workflow.etapas.analise import gerar_analise
from workflow.progresso import caso_atual, progresso, registrar
from workflow.servicos import Comparador, Extrator, LeitorDocumentos
from workflow.validacao import validar_proposta

log = logging.getLogger("aproveitamento")
EXT_PERMITIDAS = {".pdf", ".docx", ".png", ".jpg", ".jpeg", ".txt"}


def mascarar_ra(ra: str) -> str:
    return "***" + ra[-4:]


class ErroValidacao(Exception):
    pass


class Orquestrador:
    def __init__(self, sessao: Session, leitor: LeitorDocumentos, extrator: Extrator,
                 comparador: Comparador, regras: Regras, ppc_versao: str,
                 ppc_disciplinas: dict[str, DisciplinaPPC] | None = None, max_mb: int = 20):
        self.s, self.leitor, self.extrator, self.comp = sessao, leitor, extrator, comparador
        self.regras, self.ppc_versao, self.max_mb = regras, ppc_versao, max_mb
        self.ppc = ppc_disciplinas or {}

    # --- auditoria e transições
    def _audit(self, caso: CasoDB, evento: str, por: str, **det):
        self.s.add(AuditoriaDB(caso_id=caso.id, evento=evento, por=por, detalhes=det))

    def _ir(self, caso: CasoDB, destino: Estado, por: str, **det):
        validar_transicao(Estado(caso.estado), destino)
        self._audit(caso, f"{caso.estado}->{destino}", por, ppc_versao=caso.ppc_versao, **det)
        caso.estado = destino.value
        registrar(f"estado: {destino.value}", estado=destino.value, caso_id=caso.id)

    # --- INTAKE
    def criar_caso(self, nome: str, ra: str, curso: str, arquivos: dict[str, bytes], por: str) -> CasoDB:
        if not nome.strip():
            raise ErroValidacao("nome obrigatório")
        if not re.fullmatch(r"\d{4,12}", ra):  # formato provisório (doc seção 21, item 3)
            raise ErroValidacao("RA em formato inválido")
        if not curso.strip():
            raise ErroValidacao("curso obrigatório")
        if not arquivos:
            raise ErroValidacao("envie ao menos um arquivo")
        for n, c in arquivos.items():
            ext = "." + n.rsplit(".", 1)[-1].lower() if "." in n else ""
            if ext not in EXT_PERMITIDAS:
                raise ErroValidacao(f"tipo de arquivo não permitido: {n}")
            if len(c) > self.max_mb * 1024 * 1024:
                raise ErroValidacao(f"arquivo acima de {self.max_mb} MB: {n}")
        caso = CasoDB(id=uuid.uuid4().hex[:12], nome=nome.strip(), curso=curso.strip(), ra_mascarado=mascarar_ra(ra),
                      ppc_versao=self.ppc_versao, estado=Estado.INTAKE.value,
                      arquivos=list(arquivos))
        self.s.add(caso)
        progresso.iniciar(caso.id)
        registrar(f"caso criado ({len(arquivos)} arquivo(s))", caso_id=caso.id)
        self._audit(caso, "caso_criado", por, arquivos=list(arquivos))
        self.s.commit()
        return caso

    def processar(self, caso: CasoDB, arquivos: dict[str, bytes], por: str = "sistema") -> CasoDB:
        caso_atual.set(caso.id)
        try:
            self._extrair(caso, arquivos, por)
            self._comparar(caso, por)
        except Exception as e:  # noqa: BLE001
            etapa = caso.estado
            log.exception("caso %s falhou na etapa %s", caso.id, etapa)  # traceback no log do servidor
            self._ir(caso, Estado.FALHA, por, etapa=etapa, erro=type(e).__name__, mensagem=str(e)[:500])
        self.s.commit()
        return caso

    # --- EXTRAINDO
    def _extrair(self, caso, arquivos, por):
        self._ir(caso, Estado.EXTRAINDO, por)
        textos, docs = {}, []
        for n, c in arquivos.items():
            t0 = time.time()
            registrar(f"lendo documento {n!r} ({len(c) // 1024} KB)...")
            textos[n] = self.leitor.ler(n, c)
            registrar(f"documento lido: {len(textos[n])} caracteres em {time.time() - t0:.0f}s")
            docs.append({"arquivo": n, "caracteres": len(textos[n])})
        registrar("extraindo disciplinas com o agente Extrator...")
        discs = self.extrator.extrair(textos)
        registrar(f"extração concluída: {len(discs)} disciplina(s)")
        caso.disciplinas = [d.model_dump() for d in discs]
        caso.contexto = {"documentos": docs, "identificacao": dict(getattr(self.extrator, "identificacao", {}) or {})}
        caso.pendencias = [
            {"disciplina_id": d.id, "campo": campo}
            for d in discs for campo, ok in (("ementa", bool(d.ementa)), ("carga_horaria", d.carga_horaria is not None)) if not ok
        ]
        self._audit(caso, "disciplinas_extraidas", por, total=len(discs))

    # --- COMPARANDO
    def _comparar(self, caso, por):
        self._ir(caso, Estado.COMPARANDO, por)
        discs = {d["id"]: DisciplinaOrigem(**d) for d in caso.disciplinas}
        registrar(f"comparando {len(discs)} disciplina(s) com o PPC (agente Comparador)...")
        res = self.comp.comparar(ContextoCaso(
            caso_id=caso.id, nome=caso.nome, ra_mascarado=caso.ra_mascarado, curso=caso.curso,
            ppc_versao=caso.ppc_versao, disciplinas=list(discs.values())))
        registrar(f"agente registrou {len(res.itens)} proposta(s); aplicando regras do backend (R1, R2, R3, citações)...")
        propostas = [self._aplicar_regras(it, discs, res.contexto) for it in res.itens]
        caso.propostas = propostas
        caso.contexto = {**(caso.contexto or {}), "matriz": res.matriz, "texto_agente": res.analise}
        caso.analise = gerar_analise(caso, self.regras)
        self._audit(caso, "comparacao_concluida", por, execucoes=res.execucao_ids, itens=len(propostas))
        self._ir(caso, Estado.AGUARDANDO_REVISAO, por, itens=len(propostas))

    @staticmethod
    def _situacao(origens) -> str:
        """Critério eliminatório (prompt, seção 1): só disciplina comprovadamente aprovada fundamenta aproveitamento."""
        APROV = {"aprovado", "aprovada", "aprovado(a)", "aprov", "ap"}
        JA = {"aproveitado", "aproveitada", "dispensado", "dispensada", "equivalente"}
        for o in origens:
            sit = (o.situacao or "").strip().lower()
            if not sit:
                return "ausente"
            if sit in JA:
                return "ja_aproveitada"
            if sit not in APROV:  # reprovado, DP, cursando, trancado, cancelado, ambígua, desconhecida
                return "inadequada"
        return "ok"

    @staticmethod
    def _ch_h_relogio(item: ItemProposta, contexto: dict):
        """CH da disciplina Mackenzie em h/r vinda dos metadados do índice (não do que o agente declara)."""
        for c in contexto.values():
            if c.tipo == "disciplina" and c.codigo and c.codigo == item.disciplina_ppc_codigo and c.ch_h_relogio:
                return c.ch_h_relogio
        return item.ch_ppc

    def _aplicar_regras(self, item: ItemProposta, discs: dict, contexto: dict) -> dict:
        """O backend prevalece sobre o agente: R1, R2, R3 e citações são determinísticos."""
        ids = item.ids_origem or [item.disciplina_origem_id]
        origens = [discs[i] for i in ids if i in discs]
        ppc = self.ppc.get(item.disciplina_ppc_codigo or "")
        ch_ppc = ppc.carga_horaria if ppc else self._ch_h_relogio(item, contexto)
        det = avaliar_item(origens, ch_ppc)
        grupo, regra, nota = item.grupo or "C", item.regra_aplicada, []
        sit = self._situacao(origens)
        if not origens:
            grupo, regra = "C", "origem_desconhecida"
        elif sit == "inadequada":
            grupo, regra = "B", "status_inadequado"
        elif sit in ("ja_aproveitada", "ausente") and grupo == "A":
            grupo, regra = "C", f"status_{sit}"
        elif det["sem_carga_horaria"]:
            grupo, regra = "B", "R1"
        elif det["mais_de_10_anos"]:
            grupo, regra = ("C", "R3") if grupo != "B" else (grupo, regra)
        elif det["carga_menor_que_ppc"]:
            grupo, regra = "B", "R2"
        elif det["sem_data_conclusao"] and grupo == "A":
            grupo, regra = "C", "sem_data_conclusao"
        if grupo != item.grupo:
            nota.append(f"[Backend: grupo {item.grupo} -> {grupo} por {regra}]")
        item = item.model_copy(update={
            "grupo": grupo, "regra_aplicada": regra, "status": GRUPO_PARA_STATUS[grupo],
            "justificativa": " ".join([*nota, item.justificativa])})
        if item.status == "aproveitavel":  # citação inválida ou sem ementa -> requer_analise
            item = validar_proposta(item, contexto, self.regras)
            if not det["tem_ementa"]:
                item = item.model_copy(update={"status": "requer_analise", "grupo": "C"})
        return {**item.model_dump(), "regras": {**det, "ch_ppc": ch_ppc}}

    # --- AGUARDANDO_REVISAO
    def registrar_decisoes(self, caso: CasoDB, decisoes: list[Decisao]) -> CasoDB:
        if caso.estado != Estado.AGUARDANDO_REVISAO:
            raise ErroValidacao(f"caso em {caso.estado}; decisões não aceitas")
        ids = {p["disciplina_origem_id"] for p in caso.propostas}
        for d in decisoes:
            if d.item_id not in ids:
                raise ErroValidacao(f"item inexistente: {d.item_id}")
            if d.acao == "alterar" and not d.justificativa:
                raise ErroValidacao("alterar exige justificativa")
            self.s.add(DecisaoDB(caso_id=caso.id, dados=d.model_dump(mode="json")))
            self._audit(caso, "decisao", d.decidido_por, item=d.item_id, acao=d.acao)
        self.s.flush()
        if ids <= {x.dados["item_id"] for x in self.decisoes(caso.id)}:
            self._ir(caso, Estado.RELATORIO, decisoes[-1].decidido_por if decisoes else "sistema")
        self.s.commit()
        return caso

    def decisoes(self, caso_id: str) -> list[DecisaoDB]:
        return list(self.s.query(DecisaoDB).filter_by(caso_id=caso_id).order_by(DecisaoDB.pk))

    def decisoes_finais(self, caso_id: str) -> dict[str, dict]:
        return {d.dados["item_id"]: d.dados for d in self.decisoes(caso_id)}  # última vence

    def concluir(self, caso: CasoDB, por: str):
        self._ir(caso, Estado.CONCLUIDO, por)
        self.s.commit()
