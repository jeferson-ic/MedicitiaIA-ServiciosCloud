"""Lógica de la agenda: horarios libres, agendar, listar y cancelar citas."""
from datetime import date, datetime, time, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.config import ahora
from app.database import Cita, Medico, Paciente

# Horarios de atención: de 8 a 12 y de 14 a 17 (citas de 1 hora)
HORARIOS = [time(h, 0) for h in (8, 9, 10, 11, 12, 14, 15, 16, 17)]


def especialidades(s: Session) -> list[str]:
    return sorted({m.especialidad for m in s.scalars(select(Medico))})


def medicos_por_especialidad(s: Session, especialidad: str) -> list[Medico]:
    return list(s.scalars(select(Medico).where(Medico.especialidad == especialidad)))


def obtener_o_crear_paciente(s: Session, chat_id: int, nombre: str) -> Paciente:
    paciente = s.scalar(select(Paciente).where(Paciente.chat_id == chat_id))
    if paciente is None:
        paciente = Paciente(chat_id=chat_id, nombre=nombre)
        s.add(paciente)
        s.commit()
    return paciente


def horarios_libres(s: Session, medico_id: int, dia: date) -> list[time]:
    inicio = datetime.combine(dia, time.min)
    fin = inicio + timedelta(days=1)
    ocupadas = s.scalars(
        select(Cita).where(
            Cita.medico_id == medico_id,
            Cita.fecha_hora >= inicio,
            Cita.fecha_hora < fin,
            Cita.estado == "programada",
        )
    )
    horas_ocupadas = {c.fecha_hora.time() for c in ocupadas}
    momento = ahora()
    return [h for h in HORARIOS if h not in horas_ocupadas and datetime.combine(dia, h) > momento]


def agendar_cita(s: Session, paciente_id: int, medico_id: int, fecha_hora: datetime,
                 sintomas: str = "", resumen_ia: str = "", urgencia: str = "baja") -> Cita:
    if fecha_hora <= ahora():
        raise ValueError("la fecha debe ser futura")
    if fecha_hora.time() not in horarios_libres(s, medico_id, fecha_hora.date()):
        raise ValueError("ese horario ya no está disponible")
    cita = Cita(paciente_id=paciente_id, medico_id=medico_id, fecha_hora=fecha_hora,
                sintomas=sintomas, resumen_ia=resumen_ia, urgencia=urgencia)
    s.add(cita)
    s.commit()
    return cita


def citas_de_paciente(s: Session, chat_id: int) -> list[Cita]:
    consulta = (
        select(Cita)
        .join(Paciente)
        .where(Paciente.chat_id == chat_id, Cita.estado == "programada", Cita.fecha_hora >= ahora())
        .options(joinedload(Cita.medico))
        .order_by(Cita.fecha_hora)
    )
    return list(s.scalars(consulta))


def cancelar_cita(s: Session, cita_id: int, chat_id: int) -> bool:
    """Cancela la cita solo si pertenece a ese paciente. Devuelve True si se canceló."""
    cita = s.scalar(
        select(Cita).join(Paciente)
        .where(Cita.id == cita_id, Paciente.chat_id == chat_id, Cita.estado == "programada")
    )
    if cita is None:
        return False
    cita.estado = "cancelada"
    s.commit()
    return True


def citas_del_dia(s: Session, dia: date) -> list[Cita]:
    inicio = datetime.combine(dia, time.min)
    consulta = (
        select(Cita)
        .where(Cita.fecha_hora >= inicio, Cita.fecha_hora < inicio + timedelta(days=1))
        .options(joinedload(Cita.medico), joinedload(Cita.paciente))
        .order_by(Cita.fecha_hora)
    )
    return list(s.scalars(consulta))


def citas_para_recordar(s: Session, momento: datetime) -> list[Cita]:
    """Citas programadas en las próximas 24 horas que aún no tienen recordatorio."""
    consulta = (
        select(Cita)
        .where(
            Cita.estado == "programada",
            Cita.recordatorio_enviado.is_(False),
            Cita.fecha_hora > momento,
            Cita.fecha_hora <= momento + timedelta(hours=24),
        )
        .options(joinedload(Cita.medico), joinedload(Cita.paciente))
    )
    return list(s.scalars(consulta))