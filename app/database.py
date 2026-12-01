"""Modelos de la base de datos (SQLite) y datos iniciales de médicos."""
from datetime import datetime
from pathlib import Path

from sqlalchemy import ForeignKey, String, Text, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from app.config import DB_PATH


class Base(DeclarativeBase):
    pass


class Medico(Base):
    __tablename__ = "medicos"
    id: Mapped[int] = mapped_column(primary_key=True)
    nombre: Mapped[str] = mapped_column(String(100))
    especialidad: Mapped[str] = mapped_column(String(50))


class Paciente(Base):
    __tablename__ = "pacientes"
    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(unique=True)  # ID del chat de Telegram
    nombre: Mapped[str] = mapped_column(String(100))


class Cita(Base):
    __tablename__ = "citas"
    id: Mapped[int] = mapped_column(primary_key=True)
    paciente_id: Mapped[int] = mapped_column(ForeignKey("pacientes.id"))
    medico_id: Mapped[int] = mapped_column(ForeignKey("medicos.id"))
    fecha_hora: Mapped[datetime]
    sintomas: Mapped[str] = mapped_column(Text, default="")
    resumen_ia: Mapped[str] = mapped_column(Text, default="")
    urgencia: Mapped[str] = mapped_column(String(10), default="baja")  # baja, media, alta
    estado: Mapped[str] = mapped_column(String(15), default="programada")  # o cancelada
    recordatorio_enviado: Mapped[bool] = mapped_column(default=False)

    paciente: Mapped[Paciente] = relationship()
    medico: Mapped[Medico] = relationship()


def crear_engine(ruta: str = DB_PATH):
    Path(ruta).parent.mkdir(parents=True, exist_ok=True)
    return create_engine(f"sqlite:///{ruta}")


engine = crear_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

MEDICOS_INICIALES = [
    ("Dra. Ana Torres", "Medicina general"),
    ("Dr. Luis Ramos", "Medicina general"),
    ("Dra. Carmen Díaz", "Pediatría"),
    ("Dr. Jorge Salas", "Cardiología"),
    ("Dra. Rosa Vega", "Dermatología"),
]


def init_db() -> None:
    """Crea las tablas y carga los médicos la primera vez."""
    Base.metadata.create_all(engine)
    with SessionLocal() as s:
        if s.query(Medico).count() == 0:
            s.add_all([Medico(nombre=n, especialidad=e) for n, e in MEDICOS_INICIALES])
            s.commit()


if __name__ == "__main__":
    init_db()
    print("Base de datos lista en", DB_PATH)