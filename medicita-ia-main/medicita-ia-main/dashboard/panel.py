"""Panel web de recepción con Streamlit: vista del día y vista del mes."""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parent.parent))  # para importar "app"

import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.orm import joinedload

from app.config import ahora
from app.database import Cita, SessionLocal, init_db

st.set_page_config(page_title="MediCita IA · Panel", page_icon="🩺", layout="wide")
init_db()

COLUMNAS = ["N.º", "Fecha", "Hora", "Paciente", "Médico", "Especialidad", "Urgencia", "Estado", "Resumen IA"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]


def cargar_citas() -> pd.DataFrame:
    with SessionLocal() as s:
        lista = s.scalars(select(Cita)
                          .options(joinedload(Cita.paciente), joinedload(Cita.medico))
                          .order_by(Cita.fecha_hora)).all()
        filas = [[c.id, c.fecha_hora.date(), c.fecha_hora.strftime("%H:%M"), c.paciente.nombre,
                  c.medico.nombre, c.medico.especialidad, c.urgencia, c.estado, c.resumen_ia]
                 for c in lista]
    df = pd.DataFrame(filas, columns=COLUMNAS)
    df["Mes"] = pd.to_datetime(df["Fecha"]).dt.to_period("M")
    return df


def nombre_mes(periodo) -> str:
    return f"{MESES[periodo.month - 1].capitalize()} {periodo.year}"


def conteo(df: pd.DataFrame, columna: str) -> pd.Series:
    return df.groupby(columna).size().sort_values(ascending=False)


# ---------- Barra lateral ----------
st.title("🩺 MediCita IA – Panel de recepción")
st.sidebar.header("Filtros")
vista = st.sidebar.radio("Vista", ["Día", "Mes"], horizontal=True)
hoy = ahora().date()

if vista == "Día":
    dia = st.sidebar.date_input("Día", value=hoy)
    solo_programadas = st.sidebar.checkbox("Solo citas programadas")
else:
    meses = sorted(set(cargar_citas()["Mes"]) | {pd.Period(hoy, "M")})
    opciones = {nombre_mes(m): m for m in meses}
    elegido = st.sidebar.selectbox("Mes", list(opciones),
                                   index=meses.index(pd.Period(hoy, "M")))
    mes = opciones[elegido]


# ---------- Vista del día ----------
@st.fragment(run_every="10s")  # se vuelve a dibujar solo cada 10 segundos
def vista_dia():
    df = cargar_citas()
    del_dia = df[df["Fecha"] == dia]
    if solo_programadas:
        del_dia = del_dia[del_dia["Estado"] == "programada"]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Citas del día", len(del_dia))
    c2.metric("Programadas", int((del_dia["Estado"] == "programada").sum()))
    c3.metric("Canceladas", int((del_dia["Estado"] == "cancelada").sum()))
    c4.metric("Urgencia alta", int((del_dia["Urgencia"] == "alta").sum()))

    st.subheader(f"Agenda del {dia:%d/%m/%Y}")
    if del_dia.empty:
        st.info("No hay citas para este día.")
    else:
        st.dataframe(del_dia.drop(columns=["Fecha", "Mes"]), use_container_width=True, hide_index=True)

    st.subheader("Citas programadas por especialidad (todas las fechas)")
    programadas = df[df["Estado"] == "programada"]
    if programadas.empty:
        st.info("Aún no hay citas programadas.")
    else:
        st.bar_chart(conteo(programadas, "Especialidad"))
    st.caption(f"Actualizado a las {ahora():%H:%M:%S} · se refresca cada 10 segundos")


# ---------- Vista del mes ----------
@st.fragment(run_every="10s")
def vista_mes():
    df = cargar_citas()
    del_mes = df[df["Mes"] == mes]
    st.subheader(f"Resumen de {nombre_mes(mes)}")
    if del_mes.empty:
        st.info("No hay citas registradas en este mes.")
        return

    total = len(del_mes)
    canceladas = int((del_mes["Estado"] == "cancelada").sum())
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total de citas", total)
    c2.metric("Atendidas", int((del_mes["Estado"] == "atendida").sum()))
    c3.metric("Programadas", int((del_mes["Estado"] == "programada").sum()))
    c4.metric("Canceladas", canceladas, f"{canceladas / total:.0%} del total", delta_color="off")
    c5.metric("Pacientes distintos", del_mes["Paciente"].nunique())

    st.markdown("**Citas por día**")
    por_dia = del_mes.groupby("Fecha").size()
    por_dia.index = [f"{d:%d}" for d in por_dia.index]
    st.bar_chart(por_dia)

    izquierda, derecha = st.columns(2)
    with izquierda:
        st.markdown("**Por especialidad**")
        st.bar_chart(conteo(del_mes, "Especialidad"), horizontal=True)
        st.markdown("**Por nivel de urgencia**")
        st.bar_chart(conteo(del_mes, "Urgencia"), horizontal=True)
    with derecha:
        st.markdown("**Por médico**")
        st.bar_chart(conteo(del_mes, "Médico"), horizontal=True)
        st.markdown("**Por estado**")
        st.bar_chart(conteo(del_mes, "Estado"), horizontal=True)

    with st.expander(f"Ver las {total} citas del mes"):
        st.dataframe(del_mes.drop(columns=["Mes"]), use_container_width=True, hide_index=True)
    st.caption(f"Actualizado a las {ahora():%H:%M:%S} · se refresca cada 10 segundos")


if vista == "Día":
    vista_dia()
else:
    vista_mes()