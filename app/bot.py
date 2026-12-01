"""Bot de Telegram: agenda de citas, consultas y preguntas frecuentes con IA."""
import asyncio
import logging
from datetime import datetime, timedelta

from telegram import ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.ext import (Application, CommandHandler, ContextTypes, ConversationHandler,
                          MessageHandler, filters)

from app import citas, ia
from app.automatizacion import enviar_reporte_diario, programar_tareas
from app.config import TELEGRAM_TOKEN, ahora
from app.database import SessionLocal, init_db

logging.basicConfig(format="%(asctime)s %(levelname)s %(name)s: %(message)s", level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)

# Pasos de la conversación para agendar
ESPECIALIDAD, MEDICO, FECHA, HORA, SINTOMAS, CONFIRMAR = range(6)
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]


def teclado(opciones: list[str], por_fila: int = 2) -> ReplyKeyboardMarkup:
    filas = [opciones[i:i + por_fila] for i in range(0, len(opciones), por_fila)]
    return ReplyKeyboardMarkup(filas, one_time_keyboard=True, resize_keyboard=True)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        f"Hola {update.effective_user.first_name} 👋, soy Sofía, la asistente virtual "
        "de la Clínica San Rafael.\n\n"
        "/agendar – reservar una cita\n"
        "/miscitas – ver tus próximas citas\n"
        "/cancelar N – cancelar la cita número N\n"
        "/salir – detener una reserva a medias\n\n"
        "También puedes escribirme cualquier pregunta sobre horarios, precios o requisitos."
    )


async def agendar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    with SessionLocal() as s:
        opciones = citas.especialidades(s)
    await update.message.reply_text("¿Qué especialidad necesitas?", reply_markup=teclado(opciones))
    return ESPECIALIDAD


async def elegir_especialidad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with SessionLocal() as s:
        medicos = citas.medicos_por_especialidad(s, update.message.text)
    if not medicos:
        await update.message.reply_text("Elige una especialidad de los botones, por favor.")
        return ESPECIALIDAD
    context.user_data["medicos"] = {m.nombre: m.id for m in medicos}
    await update.message.reply_text("¿Con qué médico?",
                                    reply_markup=teclado(list(context.user_data["medicos"])))
    return MEDICO


async def elegir_medico(update: Update, context: ContextTypes.DEFAULT_TYPE):
    medico_id = context.user_data["medicos"].get(update.message.text)
    if medico_id is None:
        await update.message.reply_text("Elige un médico de los botones, por favor.")
        return MEDICO
    context.user_data["medico_id"] = medico_id
    context.user_data["medico_nombre"] = update.message.text
    fechas, dia = {}, ahora().date()
    while len(fechas) < 6:  # los próximos 6 días hábiles (sin domingos)
        dia += timedelta(days=1)
        if dia.weekday() != 6:
            fechas[f"{DIAS[dia.weekday()]} {dia:%d/%m}"] = dia
    context.user_data["fechas"] = fechas
    await update.message.reply_text("¿Qué día?", reply_markup=teclado(list(fechas), 3))
    return FECHA


async def elegir_fecha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    dia = context.user_data["fechas"].get(update.message.text)
    if dia is None:
        await update.message.reply_text("Elige un día de los botones, por favor.")
        return FECHA
    with SessionLocal() as s:
        libres = citas.horarios_libres(s, context.user_data["medico_id"], dia)
    if not libres:
        await update.message.reply_text("Ese día no hay horarios libres. Elige otro día.",
                                        reply_markup=teclado(list(context.user_data["fechas"]), 3))
        return FECHA
    context.user_data["dia"] = dia
    await update.message.reply_text("¿A qué hora?",
                                    reply_markup=teclado([h.strftime("%H:%M") for h in libres], 3))
    return HORA


async def elegir_hora(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        hora = datetime.strptime(update.message.text, "%H:%M").time()
    except ValueError:
        await update.message.reply_text("Elige una hora de los botones, por favor.")
        return HORA
    context.user_data["fecha_hora"] = datetime.combine(context.user_data["dia"], hora)
    await update.message.reply_text(
        "Cuéntame en pocas palabras tus síntomas o el motivo de la consulta.",
        reply_markup=ReplyKeyboardRemove(),
    )
    return SINTOMAS


async def recibir_sintomas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    texto = update.message.text
    await update.message.reply_text("Un momento, preparo el resumen para el médico…")
    triaje = await asyncio.to_thread(ia.resumir_sintomas, texto)  # no bloquea el bot
    context.user_data["sintomas"] = texto
    context.user_data["triaje"] = triaje
    if triaje["urgencia"] == "alta":
        await update.message.reply_text(
            "⚠️ Lo que describes podría necesitar atención inmediata. Llama al 106 (SAMU) "
            "o acude a la emergencia más cercana. Si aun así quieres la cita, confírmala abajo."
        )
    fh = context.user_data["fecha_hora"]
    await update.message.reply_text(
        f"Revisa tu cita:\n\n"
        f"Médico: {context.user_data['medico_nombre']}\n"
        f"Fecha: {fh:%d/%m/%Y} a las {fh:%H:%M}\n"
        f"Resumen para el médico: {triaje['resumen']}\n\n¿Confirmas?",
        reply_markup=teclado(["Sí, confirmar", "No, cancelar"]),
    )
    return CONFIRMAR


async def confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = context.user_data
    if not update.message.text.startswith("Sí"):
        await update.message.reply_text("Listo, no se agendó la cita.", reply_markup=ReplyKeyboardRemove())
        datos.clear()
        return ConversationHandler.END
    try:
        with SessionLocal() as s:
            paciente = citas.obtener_o_crear_paciente(
                s, update.effective_chat.id, update.effective_user.full_name)
            cita = citas.agendar_cita(
                s, paciente.id, datos["medico_id"], datos["fecha_hora"], datos["sintomas"],
                datos["triaje"]["resumen"], datos["triaje"]["urgencia"])
        fh = datos["fecha_hora"]
        await update.message.reply_text(
            f"✅ Cita N.º {cita.id} confirmada para el {fh:%d/%m} a las {fh:%H:%M}. "
            "Te enviaré un recordatorio un día antes.",
            reply_markup=ReplyKeyboardRemove(),
        )
    except ValueError as error:
        await update.message.reply_text(f"No se pudo agendar: {error}. Intenta otra vez con /agendar.",
                                        reply_markup=ReplyKeyboardRemove())
    datos.clear()
    return ConversationHandler.END


async def salir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.clear()
    await update.message.reply_text("Reserva detenida.", reply_markup=ReplyKeyboardRemove())
    return ConversationHandler.END


async def mis_citas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with SessionLocal() as s:
        lista = citas.citas_de_paciente(s, update.effective_chat.id)
    if not lista:
        await update.message.reply_text("No tienes citas próximas. Usa /agendar para reservar.")
        return
    lineas = [f"N.º {c.id}: {c.fecha_hora:%d/%m %H:%M} con {c.medico.nombre} ({c.medico.especialidad})"
              for c in lista]
    await update.message.reply_text(
        "Tus próximas citas:\n" + "\n".join(lineas) + "\n\nPara cancelar: /cancelar N")


async def cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args or not context.args[0].isdigit():
        await update.message.reply_text("Escribe el número de la cita. Ejemplo: /cancelar 12")
        return
    with SessionLocal() as s:
        cancelada = citas.cancelar_cita(s, int(context.args[0]), update.effective_chat.id)
    await update.message.reply_text(
        "Cita cancelada." if cancelada else "No encontré esa cita entre tus citas próximas.")


async def mi_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(f"El ID de este chat es {update.effective_chat.id}")


async def reporte(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await enviar_reporte_diario(context, chat_id=update.effective_chat.id)


async def pregunta_libre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.chat.send_action("typing")
    respuesta = await asyncio.to_thread(ia.responder_pregunta, update.message.text)
    await update.message.reply_text(respuesta)


def main() -> None:
    if not TELEGRAM_TOKEN:
        raise SystemExit("Falta TELEGRAM_TOKEN en el archivo .env")
    init_db()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    texto = filters.TEXT & ~filters.COMMAND
    app.add_handler(ConversationHandler(
        entry_points=[CommandHandler("agendar", agendar)],
        states={
            ESPECIALIDAD: [MessageHandler(texto, elegir_especialidad)],
            MEDICO: [MessageHandler(texto, elegir_medico)],
            FECHA: [MessageHandler(texto, elegir_fecha)],
            HORA: [MessageHandler(texto, elegir_hora)],
            SINTOMAS: [MessageHandler(texto, recibir_sintomas)],
            CONFIRMAR: [MessageHandler(texto, confirmar)],
        },
        fallbacks=[CommandHandler("salir", salir)],
    ))
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("miscitas", mis_citas))
    app.add_handler(CommandHandler("cancelar", cancelar))
    app.add_handler(CommandHandler("miid", mi_id))
    app.add_handler(CommandHandler("reporte", reporte))
    app.add_handler(MessageHandler(texto, pregunta_libre))  # todo lo demás va a la IA
    programar_tareas(app)
    logging.info("Bot iniciado. Presiona Ctrl+C para detenerlo.")
    asyncio.set_event_loop(asyncio.new_event_loop())  # necesario desde Python 3.14
    app.run_polling()


if __name__ == "__main__":
    main()