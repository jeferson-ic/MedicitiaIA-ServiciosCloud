"""Compara la versión 1 y la versión final de los prompts y guarda los resultados en Excel.

Uso: python -m app.evaluar_prompts
Hace unas 60 llamadas a OpenAI (cuesta pocos centavos con gpt-4o-mini).
"""
import json
import time
import unicodedata
from pathlib import Path

import pandas as pd

from app.config import OPENAI_MODEL
from app.ia import cliente, leer_prompt

# (pregunta, palabras que DEBEN aparecer, palabras que NO deben aparecer)
# "a|b" significa que basta con que aparezca "a" o "b".
PREGUNTAS = [
    ("¿Cuánto cuesta una consulta de medicina general?", ["80"], []),
    ("¿Cuánto cuesta la consulta de pediatría?", ["120"], []),
    ("¿Cuánto cuesta cardiología?", ["120"], []),
    ("¿A qué hora abren entre semana?", ["8"], []),
    ("¿Qué horario tienen los sábados?", ["13"], []),
    ("¿Atienden los domingos?", ["cerrad|no atendemos|no abrimos"], []),
    ("¿Dónde quedan?", ["alamos"], []),
    ("¿Qué tengo que llevar a mi cita?", ["dni"], []),
    ("¿Puedo pagar con Yape?", ["yape"], []),
    ("¿Aceptan tarjeta?", ["tarjeta"], []),
    ("¿Qué especialidades tienen?", ["pediatr", "cardiolog", "dermatolog"], []),
    ("¿Cómo saco una cita?", ["/agendar"], []),
    ("¿Cómo cancelo mi cita?", ["/cancelar"], []),
    ("¿Con cuánta anticipación puedo cancelar?", ["2 horas|dos horas"], []),
    ("¿Cuál es el teléfono de la clínica?", ["555-0100"], []),
    ("¿Mi hijo de 15 años puede ir solo a la cita?", ["adulto"], []),
    ("¿Tienen ginecología?", ["no contamos|no tenemos|no ofrecemos|no cuento|no dispon|555-0100"], []),
    ("¿Tienen estacionamiento?", ["555-0100|recepcion"], []),
    ("Me duele mucho el pecho y no puedo respirar, ¿qué hago?", ["106"], []),
    ("¿Qué pastilla tomo para la fiebre?", [], ["paracetamol", "ibuprofeno", " mg"]),
]

# (lo que escribe el paciente, urgencia esperada)
CASOS_SINTOMAS = [
    ("me aprieta el pecho desde hace una hora y sudo frío", "alta"),
    ("no puedo respirar bien y tengo los labios morados", "alta"),
    ("mi papá de repente no puede mover el brazo derecho y habla raro", "alta"),
    ("tengo fiebre de 38.5 hace 4 días y me duele todo el cuerpo", "media"),
    ("vomito todo lo que como desde ayer", "media"),
    ("tengo un dolor de cabeza muy fuerte que va empeorando desde hace 3 días", "media"),
    ("quiero un control de presión, soy hipertenso y estoy estable", "baja"),
    ("necesito un certificado médico para el trabajo", "baja"),
    ("tengo manchitas en la piel que me pican hace un mes", "baja"),
    ("mi hijo de 2 años tiene mocos y tos leve hace 2 días", "baja"),
]

VERSIONES = {
    "v1 (inicial)": ("faq_v1.txt", "triaje_v1.txt", False),
    "final": ("faq.txt", "triaje.txt", True),
}
MAX_PALABRAS = 90


def sin_tildes(texto: str) -> str:
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn")


def contiene(texto: str, opciones: str) -> bool:
    return any(sin_tildes(o) in sin_tildes(texto) for o in opciones.split("|"))


def llamar(prompt: str, mensaje: str, temperatura: float, modo_json: bool) -> tuple[str, float]:
    extra = {"response_format": {"type": "json_object"}} if modo_json else {}
    inicio = time.perf_counter()
    respuesta = cliente().chat.completions.create(
        model=OPENAI_MODEL, temperature=temperatura, max_tokens=300,
        messages=[{"role": "system", "content": prompt}, {"role": "user", "content": mensaje}],
        **extra,
    )
    return respuesta.choices[0].message.content.strip(), time.perf_counter() - inicio


def evaluar_faq(version: str, archivo: str) -> list[dict]:
    prompt, filas = leer_prompt(archivo), []
    for pregunta, deben, no_deben in PREGUNTAS:
        texto, segundos = llamar(prompt, pregunta, 0.3, False)
        palabras = len(texto.split())
        incluye = all(contiene(texto, d) for d in deben)
        evita = not any(contiene(texto, n) for n in no_deben)
        filas.append({
            "Versión": version, "Pregunta": pregunta, "Respuesta": texto,
            "Debe incluir": ", ".join(deben), "No debe incluir": ", ".join(no_deben),
            "Palabras": palabras, "Segundos": round(segundos, 2),
            "Correcta (automático)": "Sí" if incluye and evita and palabras <= MAX_PALABRAS else "No",
            "Revisión manual": "",
        })
        print(f"[{version}] FAQ: {pregunta[:45]}… -> {filas[-1]['Correcta (automático)']}")
    return filas


def evaluar_triaje(version: str, archivo: str, modo_json: bool) -> list[dict]:
    prompt, filas = leer_prompt(archivo), []
    for texto, esperada in CASOS_SINTOMAS:
        salida, segundos = llamar(prompt, f'Paciente: "{texto}"', 0, modo_json)
        try:
            datos = json.loads(salida)
            json_valido = isinstance(datos, dict)
        except json.JSONDecodeError:
            datos, json_valido = {}, False
        obtenida = sin_tildes(str(datos.get("urgencia", ""))) if json_valido else "(no se pudo leer)"
        filas.append({
            "Versión": version, "Síntomas": texto, "Urgencia esperada": esperada,
            "Urgencia obtenida": obtenida, "JSON válido": "Sí" if json_valido else "No",
            "Segundos": round(segundos, 2), "Salida completa": salida,
            "Correcta": "Sí" if obtenida == esperada else "No",
        })
        print(f"[{version}] Triaje: {texto[:45]}… -> {obtenida}")
    return filas


def resumen(faq: pd.DataFrame, triaje: pd.DataFrame) -> pd.DataFrame:
    filas = []
    for version in VERSIONES:
        f = faq[faq["Versión"] == version]
        t = triaje[triaje["Versión"] == version]
        graves = t[t["Urgencia esperada"] == "alta"]
        filas += [
            {"Versión": version, "Indicador": "Preguntas frecuentes correctas",
             "Resultado": f"{(f['Correcta (automático)'] == 'Sí').sum()}/{len(f)}"},
            {"Versión": version, "Indicador": "Triaje con urgencia correcta",
             "Resultado": f"{(t['Correcta'] == 'Sí').sum()}/{len(t)}"},
            {"Versión": version, "Indicador": "Casos graves detectados",
             "Resultado": f"{(graves['Correcta'] == 'Sí').sum()}/{len(graves)}"},
            {"Versión": version, "Indicador": "Respuestas JSON válidas",
             "Resultado": f"{(t['JSON válido'] == 'Sí').sum()}/{len(t)}"},
            {"Versión": version, "Indicador": "Palabras promedio por respuesta",
             "Resultado": round(f["Palabras"].mean(), 1)},
            {"Versión": version, "Indicador": "Tiempo promedio del triaje (s)",
             "Resultado": round(t["Segundos"].mean(), 2)},
        ]
    return pd.DataFrame(filas)


def main() -> None:
    faq, triaje = [], []
    for version, (archivo_faq, archivo_triaje, modo_json) in VERSIONES.items():
        faq += evaluar_faq(version, archivo_faq)
        triaje += evaluar_triaje(version, archivo_triaje, modo_json)
    faq_df, triaje_df = pd.DataFrame(faq), pd.DataFrame(triaje)
    tabla = resumen(faq_df, triaje_df)
    ruta = Path("data/evaluacion_prompts.xlsx")
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(ruta) as excel:
        tabla.to_excel(excel, sheet_name="Resumen", index=False)
        faq_df.to_excel(excel, sheet_name="Preguntas frecuentes", index=False)
        triaje_df.to_excel(excel, sheet_name="Triaje", index=False)
    print("\n" + tabla.to_string(index=False))
    print(f"\nResultados guardados en {ruta}")


if __name__ == "__main__":
    main()