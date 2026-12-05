"""Un incidente: un punto del mapa con su tipo de peligro, su distrito y su origen.

El origen puede ser automático (INGEMMET), reportado por una brigada o detectado por vecinos
(tres vecinos distintos con fotos de agua turbia en el mismo punto).
Los tiempos se guardan para medir cuánto tarda la plataforma: primera señal → difusión a la comunidad.
"""
from dataclasses import dataclass


ORIGENES = ("automatico", "brigada", "vecinos")


@dataclass(frozen=True)
class Incidente:
    id: int
    tipo: str
    distrito: str
    region: str
    lat: float | None
    lon: float | None
    fuente: str
    origen: str
    nivel_fuente: object = None
    primera_senal: str | None = None   # ISO 8601, hora de la primera foto del caso
    difundido_en: str | None = None    # ISO 8601, hora en que la alerta salió a la comunidad

    def __post_init__(self) -> None:
        if self.origen not in ORIGENES:
            raise ValueError(f"Origen no válido: {self.origen}")
        if self.lat is not None and not -90 <= self.lat <= 90:
            raise ValueError("Latitud fuera de rango")
        if self.lon is not None and not -180 <= self.lon <= 180:
            raise ValueError("Longitud fuera de rango")
