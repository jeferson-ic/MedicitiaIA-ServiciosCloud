"""Configuración: lee las claves del archivo .env y define la hora local."""
import os
from datetime import datetime
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

load_dotenv()

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
RECEPCION_CHAT_ID = os.getenv("RECEPCION_CHAT_ID", "")
DB_PATH = os.getenv("DB_PATH", "data/citas.db")
ZONA_HORARIA = "America/Lima"


def ahora() -> datetime:
    """Fecha y hora actual de Lima, sin zona horaria (así se guarda en la base)."""
    return datetime.now(ZoneInfo(ZONA_HORARIA)).replace(tzinfo=None)