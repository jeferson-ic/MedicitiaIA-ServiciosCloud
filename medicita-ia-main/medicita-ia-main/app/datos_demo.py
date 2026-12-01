"""Crea citas ficticias para que el panel tenga datos en la demostración.

- Citas pasadas de los últimos 30 días (atendidas o canceladas), para las estadísticas del mes.
- Citas futuras de los próximos 30 días (programadas).
"""
import random
from datetime import datetime, timedelta

from app import citas
from app.config import ahora
from app.database import Cita, Medico, SessionLocal, init_db

NOMBRES = ["Lucía Quispe", "Carlos Mendoza", "María Huamán", "José Flores", "Valeria Rojas",
           "Diego Castillo", "Andrea Chávez", "Miguel Torres", "Sofía Vargas", "Renzo Paredes",
           "Camila Ríos", "Jorge Salazar", "Daniela Ponce", "Luis Gutiérrez", "Fiorella Campos"]
RESUMENES = [("Control de presión arterial.", "baja"),
             ("Fiebre de 3 días y tos seca.", "media"),
             ("Lesiones en piel con picazón de 2 semanas.", "baja"),
             ("Dolor de garganta y malestar general.", "baja"),
             ("Vómitos persistentes desde ayer.", "media"),
             ("Opresión en el pecho al subir escaleras.", "alta")]
CITAS_PASADAS = 30
CITAS_FUTURAS = 35


def main() -> None:
    init_db()
    pasadas = futuras = 0
    with SessionLocal() as s:
        medicos = s.query(Medico).all()
        pacientes = [citas.obtener_o_crear_paciente(s, 900000 + i, n)  # chats ficticios
                     for i, n in enumerate(NOMBRES)]

        # Citas pasadas: se guardan directo porque la agenda no permite fechas pasadas
        for _ in range(CITAS_PASADAS):
            dia = (ahora() - timedelta(days=random.randint(1, 30))).date()
            if dia.weekday() == 6:  # domingo cerrado
                continue
            hora = random.choice(citas.HORARIOS)
            resumen, urgencia = random.choice(RESUMENES)
            s.add(Cita(paciente_id=random.choice(pacientes).id, medico_id=random.choice(medicos).id,
                       fecha_hora=datetime.combine(dia, hora), sintomas="(dato de demostración)",
                       resumen_ia=resumen, urgencia=urgencia, recordatorio_enviado=True,
                       estado=random.choices(["atendida", "cancelada"], weights=[85, 15])[0]))
            pasadas += 1
        s.commit()

        # Citas futuras: usan la misma lógica que el bot (sin cruces de horario)
        for _ in range(CITAS_FUTURAS):
            medico = random.choice(medicos)
            dia = (ahora() + timedelta(days=random.randint(0, 30))).date()
            libres = citas.horarios_libres(s, medico.id, dia)
            if dia.weekday() == 6 or not libres:
                continue
            resumen, urgencia = random.choice(RESUMENES)
            citas.agendar_cita(s, random.choice(pacientes).id, medico.id,
                               datetime.combine(dia, random.choice(libres)),
                               "(dato de demostración)", resumen, urgencia)
            futuras += 1
    print(f"Citas de demostración creadas: {pasadas} pasadas y {futuras} futuras")


if __name__ == "__main__":
    main()