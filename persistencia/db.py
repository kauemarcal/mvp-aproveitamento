from datetime import UTC, datetime

from sqlalchemy.pool import StaticPool
from sqlalchemy import JSON, DateTime, ForeignKey, Integer, String, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker


def agora() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class CasoDB(Base):
    __tablename__ = "casos"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    nome: Mapped[str] = mapped_column(String)
    ra_mascarado: Mapped[str] = mapped_column(String)
    curso: Mapped[str] = mapped_column(String, default="")
    analise: Mapped[str] = mapped_column(String, default="")
    ppc_versao: Mapped[str] = mapped_column(String)
    thread_id: Mapped[str | None] = mapped_column(String, nullable=True)
    estado: Mapped[str] = mapped_column(String)
    arquivos: Mapped[list] = mapped_column(JSON, default=list)
    disciplinas: Mapped[list] = mapped_column(JSON, default=list)
    pendencias: Mapped[list] = mapped_column(JSON, default=list)
    propostas: Mapped[list] = mapped_column(JSON, default=list)
    contexto: Mapped[dict] = mapped_column(JSON, default=dict)  # matriz, documentos, identificação (extração)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


class DecisaoDB(Base):
    __tablename__ = "decisoes"
    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    caso_id: Mapped[str] = mapped_column(ForeignKey("casos.id"))
    dados: Mapped[dict] = mapped_column(JSON)


class AuditoriaDB(Base):
    __tablename__ = "auditoria"
    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    caso_id: Mapped[str] = mapped_column(ForeignKey("casos.id"))
    evento: Mapped[str] = mapped_column(String)
    por: Mapped[str] = mapped_column(String)
    detalhes: Mapped[dict] = mapped_column(JSON, default=dict)
    em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora)


def criar_sessionmaker(url: str) -> sessionmaker[Session]:
    args = {"check_same_thread": False} if url.startswith("sqlite") else {}
    extra = {"poolclass": StaticPool} if ":memory:" in url else {}  # uma única conexão compartilhada
    engine = create_engine(url, connect_args=args, **extra)
    Base.metadata.create_all(engine)
    return sessionmaker(engine, expire_on_commit=False)
