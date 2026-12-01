"""Tareas automáticas: recordatorios de citas y reporte diario en Excel."""
import logging
from datetime import date, time
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
from sqlalchemy.orm import Session

from app import citas
from app.config import RECEPCION_CHAT_ID, ZONA_HORARIA, ahora
from app.database import SessionLocal

log = logging.getLogger(__name__)
CARPETA_REPORTES = Path("data/reportes")
COLUMNAS = ["N.º", "Hora", "Paciente", "Médico", "Especialidad", "Urgencia", "Estado", "Resumen IA"]


def generar_reporte(s: Session, dia: date, carpeta: Path = CARPETA_REPORTES) -> Path:
    """Crea un Excel con las citas del día y devuelve la ruta del archivo."""
    filas = [
        [c.id, c.fecha_hora.strftime("%H:%M"), c.paciente.nombre, c.medico.nombre,
         c.medico.especialidad, c.urgencia, c.estado, c.resumen_ia]
        for c in citas.citas_del_dia(s, dia)
    ]
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    ruta = carpeta / f"reporte_{dia:%Y-%m-%d}.xlsx"
    pd.DataFrame(filas, columns=COLUMNAS).to_excel(ruta, index=False, sheet_name="Citas")
    return ruta


async def enviar_recordatorios(context) -> None:
    """Se ejecuta cada 10 minutos: avisa a los pacientes con cita en las próximas 24 h."""
    with SessionLocal() as s:
        pendientes = citas.citas_para_recordar(s, ahora())
        for c in pendientes:
            texto = (
                f"🔔 Recordatorio: tienes cita el {c.fecha_hora:%d/%m a las %H:%M} "
                f"con {c.medico.nombre} ({c.medico.especialidad}).\n"
                f"Llega 15 minutos antes con tu DNI. Si no puedes asistir, escribe /cancelar {c.id}"
            )
            try:
                await context.bot.send_message(chat_id=c.paciente.chat_id, text=texto)
            except Exception as error:  # p. ej., pacientes de demo con chat falso
                log.warning("No se pudo avisar la cita %s: %s", c.id, error)
            c.recordatorio_enviado = True
        s.commit()
    if pendientes:
        log.info("Recordatorios procesados: %s", len(pendientes))


async def enviar_reporte_diario(context, chat_id=None) -> None:
    """Se ejecuta cada día a las 7:00: genera el Excel y lo envía a recepción."""
    destino = chat_id or RECEPCION_CHAT_ID
    with SessionLocal() as s:
        ruta = generar_reporte(s, ahora().date())
    log.info("Reporte generado: %s", ruta)
    if not destino:
        log.warning("RECEPCION_CHAT_ID está vacío: el reporte se guardó pero no se envió")
        return
    with open(ruta, "rb") as archivo:
        await context.bot.send_document(
            chat_id=int(destino), document=archivo,
            caption=f"Reporte de citas del {ahora():%d/%m/%Y}",
        )


def programar_tareas(app) -> None:
    """Registra las tareas en el programador del bot (JobQueue, basado en APScheduler)."""
    app.job_queue.run_repeating(enviar_recordatorios, interval=600, first=10, name="recordatorios")
    app.job_queue.run_daily(
        enviar_reporte_diario, time=time(7, 0, tzinfo=ZoneInfo(ZONA_HORARIA)), name="reporte_diario"
    )