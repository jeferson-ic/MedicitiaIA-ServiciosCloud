"""Pruebas automáticas: se ejecutan con 'pytest' y en GitHub Actions."""
from datetime import datetime, time, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app import citas
from app.automatizacion import generar_reporte
from app.config import ahora
from app.database import Base, Medico
from app.ia import CARPETA_PROMPTS, normalizar_triaje


@pytest.fixture
def s():
    """Base de datos temporal en memoria, nueva para cada prueba."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    Sesion = sessionmaker(bind=engine, expire_on_commit=False)
    with Sesion() as sesion:
        sesion.add(Medico(nombre="Dra. Prueba", especialidad="Pediatría"))
        sesion.commit()
        yield sesion


def manana(hora: int) -> datetime:
    return datetime.combine((ahora() + timedelta(days=1)).date(), time(hora, 0))


def test_agendar_y_listar(s):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    citas.agendar_cita(s, p.id, 1, manana(9))
    assert len(citas.citas_de_paciente(s, 111)) == 1


def test_no_permite_doble_reserva(s):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    citas.agendar_cita(s, p.id, 1, manana(10))
    with pytest.raises(ValueError):
        citas.agendar_cita(s, p.id, 1, manana(10))


def test_no_permite_fecha_pasada(s):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    with pytest.raises(ValueError):
        citas.agendar_cita(s, p.id, 1, ahora() - timedelta(days=1))


def test_cancelar_libera_horario(s):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    cita = citas.agendar_cita(s, p.id, 1, manana(11))
    assert citas.cancelar_cita(s, cita.id, 111) is True
    assert time(11, 0) in citas.horarios_libres(s, 1, manana(11).date())


def test_otro_paciente_no_puede_cancelar(s):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    cita = citas.agendar_cita(s, p.id, 1, manana(12))
    assert citas.cancelar_cita(s, cita.id, 222) is False


def test_recordatorio_solo_dentro_de_24_horas(s):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    cerca = citas.agendar_cita(s, p.id, 1, manana(9))
    citas.agendar_cita(s, p.id, 1, manana(9) + timedelta(days=3))
    pendientes = citas.citas_para_recordar(s, manana(9) - timedelta(hours=2))
    assert [c.id for c in pendientes] == [cerca.id]


def test_normalizar_triaje_corrige_valores_invalidos():
    resultado = normalizar_triaje({"urgencia": "URGENTÍSIMO"}, "me duele la cabeza")
    assert resultado["urgencia"] == "media"
    assert resultado["resumen"] == "me duele la cabeza"
    assert resultado["senales_alarma"] == []


def test_prompts_existen():
    assert (CARPETA_PROMPTS / "faq.txt").exists()
    assert "JSON" in (CARPETA_PROMPTS / "triaje.txt").read_text(encoding="utf-8")


def test_reporte_excel(s, tmp_path):
    p = citas.obtener_o_crear_paciente(s, 111, "Ana")
    citas.agendar_cita(s, p.id, 1, manana(15), resumen_ia="Control")
    ruta = generar_reporte(s, manana(15).date(), tmp_path)
    assert ruta.exists()