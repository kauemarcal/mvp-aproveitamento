"""Eventos de progresso por caso (em memória, thread-safe) + log do servidor.

Nunca grava nome de aluno, RA nem texto de documento no log do servidor: só etapas, contagens, nomes de
ferramentas e tempos. O campo `detalhe` (ex.: consulta ao PPC) vai só para a tela do coordenador."""
import contextvars
import logging
import threading
import time
from datetime import datetime

log = logging.getLogger("aproveitamento")
caso_atual: contextvars.ContextVar[str | None] = contextvars.ContextVar("caso_atual", default=None)
TERMINAIS = {"AGUARDANDO_REVISAO", "RELATORIO", "CONCLUIDO", "FALHA"}


class Progresso:
    def __init__(self):
        self._l = threading.Lock()
        self._ev: dict[str, list[dict]] = {}
        self._estado: dict[str, str] = {}
        self._t0: dict[str, float] = {}

    def iniciar(self, caso_id: str, estado: str = "INTAKE"):
        with self._l:
            self._ev[caso_id], self._estado[caso_id], self._t0[caso_id] = [], estado, time.time()

    def registrar(self, msg: str, detalhe: str | None = None, estado: str | None = None, caso_id: str | None = None,
                  nivel: int = logging.INFO):
        cid = caso_id or caso_atual.get()
        if not cid:
            return
        with self._l:
            t0 = self._t0.setdefault(cid, time.time())
            if estado:
                self._estado[cid] = estado
            self._ev.setdefault(cid, []).append({"t": round(time.time() - t0, 1), "hora": datetime.now().strftime("%H:%M:%S"),
                                                 "msg": msg, "detalhe": detalhe, "estado": self._estado.get(cid)})
        log.log(nivel, "[caso %s] %s", cid, msg)

    def obter(self, caso_id: str, desde: int = 0) -> dict | None:
        with self._l:
            if caso_id not in self._ev:
                return None
            ev = self._ev[caso_id]
            return {"estado": self._estado[caso_id], "total": len(ev), "eventos": ev[desde:],
                    "decorrido_s": round(time.time() - self._t0[caso_id], 1)}


progresso = Progresso()
registrar = progresso.registrar
