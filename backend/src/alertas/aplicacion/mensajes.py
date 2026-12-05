"""Redacción del SMS de emergencia: la IA propone el texto y la plantilla es el respaldo.

Reglas del SMS, siempre:
- Sin acentos, sin corchetes ni campos sin llenar.
- Máximo 160 caracteres (un solo SMS).
- El nivel que dice coincide con el nivel real del caso.
Si la IA no cumple estas reglas, se usa la plantilla.
"""
from dataclasses import dataclass
from typing import Protocol
import re
import unicodedata

MAX_CARACTERES = 160
NIVEL_TEXTO = {"atencion": "ATENCION", "alerta": "ALERTA", "emergencia": "EMERGENCIA"}


class ModeloDeLenguaje(Protocol):
    def completar(self, instruccion: str) -> str | None: ...


@dataclass(frozen=True)
class MensajeSugerido:
    texto: str
    origen: str  # "ia" o "plantilla"


def _sin_acentos(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def plantilla(tipo: str, distrito: str, nivel: str) -> str:
    etiqueta = NIVEL_TEXTO.get(nivel, "ALERTA")
    texto = f"QUEBRADA ALERTA: {etiqueta} por {tipo.lower()} en {distrito}. Aleje del cauce y suba a zona alta. Siga a las autoridades."
    return _sin_acentos(texto)[:MAX_CARACTERES]


def es_valido(texto: str, nivel: str) -> bool:
    if not texto or len(texto) > MAX_CARACTERES:
        return False
    if re.search(r"[\[\]{}<>]", texto) or _sin_acentos(texto) != texto:
        return False
    # Si dice un nivel, tiene que ser el del caso (nunca EMERGENCIA en un caso de alerta).
    for clave, etiqueta in NIVEL_TEXTO.items():
        if etiqueta in texto.upper() and clave != nivel:
            return False
    return "QUEBRADA ALERTA" in texto


MAX_SITUACION = 60
# Si la IA mete un consejo o una instrucción, la frase se descarta: el consejo solo puede venir de la plantilla.
PALABRAS_CONSEJO = ("consum", "beb", "tome", "tomen", "evit", "debe", "deben", "no ", "salga", "corra")
SEGURIDAD = "Aleje del cauce y suba a zona alta. Siga a las autoridades."


def _mensaje(etiqueta: str, situacion: str) -> str:
    return _sin_acentos(f"QUEBRADA ALERTA: {etiqueta} {situacion}. {SEGURIDAD}")[:MAX_CARACTERES]


def redactar_sms(tipo: str, distrito: str, nivel: str, modelo: ModeloDeLenguaje | None) -> MensajeSugerido:
    """La IA solo describe la situación en pocas palabras. Las instrucciones de seguridad y el nivel siempre
    vienen de la plantilla, así el modelo no puede inventar consejos de salud ni cambiar el nivel."""
    base = plantilla(tipo, distrito, nivel)
    if modelo is None:
        return MensajeSugerido(base, "plantilla")
    etiqueta = NIVEL_TEXTO.get(nivel, "ALERTA")
    instruccion = (
        f"Describe en UNA frase corta (maximo {MAX_SITUACION} caracteres, sin acentos, sin puntos finales, "
        "sin consejos ni instrucciones) la situacion de este caso de emergencia en Piura, Peru: "
        f"{tipo} en el distrito {distrito}. Responde solo la frase."
    )
    propuesta = modelo.completar(instruccion)
    if propuesta:
        situacion = _sin_acentos(propuesta.strip().strip('"').strip().rstrip("."))
        sospechosa = re.search(r"[\[\]{}<>\n]", situacion) or any(p in situacion.lower() for p in PALABRAS_CONSEJO)
        if 0 < len(situacion) <= MAX_SITUACION and not sospechosa:
            texto = _mensaje(etiqueta, situacion)
            if es_valido(texto, nivel):
                return MensajeSugerido(texto, "ia")
    return MensajeSugerido(base, "plantilla")
