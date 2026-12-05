"""Contrato de los paneles de brigada y autoridad: tablero, ranking, puntos, asignaciones, ruta, impacto y difusión.

Todo sale de datos que la demo sí tiene: incidentes (INGEMMET, brigadas y vecinos), fotos, vecinos con
consentimiento y el simulador de SMS. Lo que no tiene dato real se devuelve como null o vacío, nunca inventado:
- Familias y personas en el radio: no hay censo cargado → null.
- Rutas viales: no hay red de calles cargada → línea recta, marcada como aproximada.
- Lluvia prevista: no hay conexión a Open-Meteo en la demo → no entra en la prioridad.
"""
import math
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from alertas.dominio.prioridad import Factores, calcular_prioridad, normalizar
from alertas.interfaces.quebrada import ZONAS, _distancia_m, _nivel_de_incidente
from alertas.aplicacion.mensajes import redactar_sms
from alertas.infraestructura.simulador_sms import SimuladorSMS

ESTADOS_ASIGNACION = ("asignado", "en_camino", "en_campo", "cerrado")
AUDIENCIAS = ("vecinos_radio", "seguidores", "brigadistas", "autoridades")
VELOCIDAD_M_POR_MIN = 333  # ~20 km/h, para estimar el tiempo de llegada en línea recta
RADIO_ZONAS_M = 1000       # zonas INGEMMET a menos de 1 km cuentan como exposición
RADIO_DIFUSION_M = 2000    # SMS a vecinos dentro de 2 km del caso (o por distrito si no compartieron ubicación)
ZONAS_PARA_MAXIMO = 10     # si hay 10 o más zonas cerca, la exposición está al máximo


class AsignacionNueva(BaseModel):
    point_id: str
    brigade_id: str


class EstadoAsignacion(BaseModel):
    status: str


class IncidenteNuevo(BaseModel):
    point_id: str
    type: str
    level: str
    radius_m: int = 300


class VerificacionNueva(BaseModel):
    signal_confirmed: bool
    families_alerted: bool
    needs_support: bool
    notes: str | None = None


class DifusionNueva(BaseModel):
    audience: list[str] = Field(min_length=1)
    message: str = Field(min_length=5, max_length=480)
    confirm: bool | None = None


def _ahora() -> datetime:
    return datetime.now(timezone.utc)


def _fecha(texto: str) -> datetime:
    return datetime.fromisoformat(texto)


def _nivel_de_puntaje(score: float) -> str:
    """Mismos cortes que la app: 85 o más emergencia, 60 alerta, 30 atencion, resto normal."""
    if score >= 85:
        return "emergencia"
    if score >= 60:
        return "alerta"
    if score >= 30:
        return "atencion"
    return "normal"


def registrar_contrato_panel(app, incidentes, vecinos, sms: SimuladorSMS, modelo=None) -> None:
    """Monta las rutas de los paneles. Requiere que `registrar_contrato_vecino` ya haya corrido (comparte fotos y puntos).
    `modelo` es el redactor de IA (None = sin IA, se usa la plantilla)."""
    fotos: list[dict] = app.state.fotos
    punto_incidente: dict[str, int] = app.state.punto_incidente
    asignaciones: list[dict] = []
    verificaciones: dict[str, dict] = {}
    difusiones: dict[str, dict] = {}
    seguidores: dict[str, int] = {}
    router = APIRouter()

    def exigir_sesion(request: Request) -> None:
        """Los paneles requieren sesión de la demo (la misma que emite el login por SMS)."""
        token = (request.headers.get("authorization") or "").removeprefix("Bearer ").strip()
        if token not in app.state.usuarios:
            raise HTTPException(status_code=401, detail="Sesión no válida")

    def fotos_del_incidente(i) -> list[dict]:
        return [f for f in fotos if f["point_id"] == str(i.id) or punto_incidente.get(f["point_id"]) == i.id]

    def fotos_ultima_hora(i) -> int:
        limite = _ahora() - timedelta(hours=1)
        return sum(1 for f in fotos_del_incidente(i) if _fecha(f["recibida_en"]) >= limite)

    def zonas_cerca(i) -> int:
        if i.lat is None or i.lon is None:
            return 0
        return sum(1 for z in ZONAS if _distancia_m(i.lat, i.lon, z["lat"], z["lon"]) <= RADIO_ZONAS_M)

    def factores(i) -> Factores:
        return Factores(
            exposicion=normalizar(zonas_cerca(i), ZONAS_PARA_MAXIMO),
            vulnerabilidad=0.5,  # sin dato de población vulnerable cargado: valor neutro, se indica en «por qué»
            urgencia=normalizar(fotos_ultima_hora(i), 5),
        )

    def puntaje(i) -> float:
        return calcular_prioridad(factores(i)).puntaje

    def punto_resumen(i) -> dict:
        return {"id": str(i.id), "code": f"INC-{i.id}", "name": i.tipo, "type": "quebrada",
                "level": _nivel_de_incidente(i), "lat": i.lat, "lon": i.lon, "district": i.distrito,
                "score": round(puntaje(i) * 100, 1), "is_official_critical": i.origen == "automatico"}

    def buscar_incidente(punto_id: str):
        try:
            i = incidentes.obtener(int(punto_id))
        except ValueError:
            i = None
        if i is None:
            raise HTTPException(status_code=404, detail="Ese punto no existe")
        return i

    def minutos_de_respuesta(i) -> float | None:
        if i.primera_senal and i.difundido_en:
            return round((_fecha(i.difundido_en) - _fecha(i.primera_senal)).total_seconds() / 60, 1)
        return None

    @router.get("/dashboard/summary")
    def resumen(request: Request) -> dict:
        exigir_sesion(request)
        todos = incidentes.listar()
        hoy = _ahora().date()
        tiempos = [m for m in (minutos_de_respuesta(i) for i in todos) if m is not None]
        activas = {a["brigade_id"] for a in asignaciones if a["status"] in ("en_camino", "en_campo")}
        return {
            "photos_today": sum(1 for f in fotos if _fecha(f["recibida_en"]).date() == hoy),
            "points_alert": sum(1 for i in todos if _nivel_de_incidente(i) == "alerta"),
            "points_monitored": len(todos),
            "brigades_active": len(activas),
            "avg_response_min": round(sum(tiempos) / len(tiempos), 1) if tiempos else None,
        }

    @router.get("/dashboard/ranking")
    def ranking(request: Request, district: str | None = None, unassigned: bool | None = None) -> list[dict]:
        exigir_sesion(request)
        elegidos = [i for i in incidentes.listar()
                    if (not district or i.distrito.lower() == district.lower())]
        con_brigada = {a["point_id"] for a in asignaciones if a["status"] != "cerrado"}
        if unassigned:
            elegidos = [i for i in elegidos if str(i.id) not in con_brigada]
        elegidos.sort(key=puntaje, reverse=True)
        filas = []
        for orden, i in enumerate(elegidos, start=1):
            f = factores(i)
            filas.append({
                "rank": orden,
                "point": punto_resumen(i),
                "score": round(puntaje(i) * 100, 1),
                "why": (f"{zonas_cerca(i)} zona(s) INGEMMET a 1 km · {fotos_ultima_hora(i)} foto(s) en la última hora"
                        f" · vulnerabilidad sin dato (neutra)"),
                "status": "con brigada" if str(i.id) in con_brigada else "sin brigada",
                "has_brigade": str(i.id) in con_brigada,
            })
        return filas

    @router.post("/incidents", status_code=201)
    def abrir_incidente(cuerpo: IncidenteNuevo, request: Request) -> dict:
        """El frontend abre un caso sobre un punto existente. Sin censo cargado, las personas quedan en null."""
        exigir_sesion(request)
        i = buscar_incidente(cuerpo.point_id)
        return {"incident_id": str(i.id), "families_impacted": None, "people_estimated": None}

    @router.get("/layers/households")
    def hogares(request: Request) -> dict:
        exigir_sesion(request)
        return {"type": "FeatureCollection", "features": []}  # sin censo de viviendas cargado

    @router.get("/layers/access_routes")
    def capa_rutas(request: Request) -> dict:
        exigir_sesion(request)
        return {"type": "FeatureCollection", "features": []}  # sin red de calles cargada

    @router.get("/points/{punto_id}")
    def detalle(punto_id: str, request: Request) -> dict:
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        f = factores(i)
        return {**punto_resumen(i), "district": i.distrito,
                "score_breakdown": {
                    "official_critical": 25 if i.origen == "automatico" else 0,
                    "historical": round(f.exposicion * 25, 1),
                    "rain": 0,  # sin dato de lluvia prevista en la demo
                    "photos": round(f.urgencia * 30, 1),
                    "households": 0,  # sin censo cargado
                },
                "photos_last_hour": fotos_ultima_hora(i),
                "followers": seguidores.get(str(i.id), 0),
                "updated_at": _ahora().isoformat()}

    @router.get("/points/{punto_id}/photos")
    def fotos_del_punto(punto_id: str, request: Request, limit: int = 20) -> list[dict]:
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        mias = sorted(fotos_del_incidente(i), key=lambda f: f["recibida_en"], reverse=True)[:limit]
        return [{"id": f["id"], "point_id": str(i.id), "image_url": f["image_url"], "target": f["target"],
                 "signal": f["signal"], "comment": f.get("comment"), "taken_at": f["taken_at"],
                 "verified": f["signal"] in ("barro", "nivel", "caudal", "obstruido")} for f in mias]

    @router.post("/points/{punto_id}/follow", status_code=204)
    def seguir(punto_id: str, request: Request) -> None:
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        seguidores[str(i.id)] = seguidores.get(str(i.id), 0) + 1

    @router.get("/points/{punto_id}/impact")
    def impacto(punto_id: str, request: Request, radius_m: int = 300) -> dict:
        exigir_sesion(request)
        buscar_incidente(punto_id)
        # No hay censo de familias cargado en la demo: se devuelve null en vez de un número inventado.
        return {"radius_m": radius_m, "families": None, "people": None, "households": None}

    @router.get("/points/{punto_id}/routes")
    def rutas(punto_id: str, request: Request, from_lat: float, from_lon: float) -> list[dict]:
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        if i.lat is None or i.lon is None:
            return []
        distancia = round(_distancia_m(from_lat, from_lon, i.lat, i.lon))
        return [{"id": "linea-recta", "distance_m": distancia,
                 "eta_min": max(1, math.ceil(distancia / VELOCIDAD_M_POR_MIN)),
                 "via": "Línea recta (no hay red de calles cargada)",
                 "warnings": ["Ruta aproximada: no es una ruta vial. Verifica el camino en campo."],
                 "path": [[from_lat, from_lon], [i.lat, i.lon]]}]

    @router.get("/brigade/cases")
    def casos(request: Request, status: str | None = None) -> list[dict]:
        exigir_sesion(request)
        salida = []
        for a in asignaciones:
            if status and a["status"] != status:
                continue
            i = incidentes.obtener(int(a["point_id"]))
            if i is None:
                continue
            mis_fotos = fotos_del_incidente(i)
            salida.append({
                "assignment_id": a["id"], "point": punto_resumen(i),
                "title": f"{i.tipo} · {i.distrito}", "status": a["status"],
                "reports": len(mis_fotos), "reasons": [i.origen, i.fuente],
                "photos": [f["image_url"] for f in mis_fotos if f["image_url"]][:8],
                "created_at": a["creada_en"],
            })
        return salida

    @router.post("/assignments", status_code=201)
    def asignar(a: AsignacionNueva, request: Request) -> dict:
        exigir_sesion(request)
        buscar_incidente(a.point_id)
        nueva = {"id": f"as_{len(asignaciones) + 1}", "point_id": a.point_id, "brigade_id": a.brigade_id,
                 "status": "asignado", "creada_en": _ahora().isoformat()}
        asignaciones.append(nueva)
        return {"assignment_id": nueva["id"]}

    @router.patch("/assignments/{asignacion_id}")
    def cambiar_estado(asignacion_id: str, cuerpo: EstadoAsignacion, request: Request) -> None:
        exigir_sesion(request)
        if cuerpo.status not in ESTADOS_ASIGNACION:
            raise HTTPException(status_code=422, detail="Estado no válido")
        for a in asignaciones:
            if a["id"] == asignacion_id:
                a["status"] = cuerpo.status
                return None
        raise HTTPException(status_code=404, detail="Esa asignación no existe")

    @router.post("/assignments/{asignacion_id}/verification", status_code=204)
    def verificar(asignacion_id: str, cuerpo: VerificacionNueva, request: Request) -> None:
        exigir_sesion(request)
        if not any(a["id"] == asignacion_id for a in asignaciones):
            raise HTTPException(status_code=404, detail="Esa asignación no existe")
        verificaciones[asignacion_id] = {**cuerpo.model_dump(), "registrada_en": _ahora().isoformat()}

    @router.get("/incidents/{punto_id}/mensaje-sugerido")
    def mensaje_sugerido(punto_id: str, request: Request, nivel: str | None = None) -> dict:
        """Texto del SMS para este caso. La IA lo propone; si no hay clave o la respuesta no cumple las reglas, va la plantilla."""
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        sugerido = redactar_sms(i.tipo, i.distrito, nivel or _nivel_de_incidente(i), modelo)
        return {"texto": sugerido.texto, "origen": sugerido.origen}

    @router.post("/incidents/{punto_id}/broadcast/preview")
    def vista_previa(punto_id: str, cuerpo: DifusionNueva, request: Request) -> dict:
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        destinatarios = vecinos.destinatarios_para(i.lat, i.lon, i.distrito, RADIO_DIFUSION_M)
        cuentas = {"vecinos_radio": len(destinatarios)}
        # Seguidores, brigadistas y autoridades no tienen teléfono cargado en la demo: no se les envía por SMS.
        for audiencia in AUDIENCIAS[1:]:
            cuentas[audiencia] = 0
        return {"recipients": {**cuentas, "total": len(destinatarios)},
                "segments_per_sms": max(1, math.ceil(len(cuerpo.message) / 160))}

    @router.post("/incidents/{punto_id}/broadcast")
    def difundir(punto_id: str, cuerpo: DifusionNueva, request: Request) -> dict:
        exigir_sesion(request)
        i = buscar_incidente(punto_id)
        if not cuerpo.confirm:
            raise HTTPException(status_code=422, detail="Falta confirmar el envío")
        destinatarios = vecinos.destinatarios_para(i.lat, i.lon, i.distrito, RADIO_DIFUSION_M) if "vecinos_radio" in cuerpo.audience else []
        enviados = sum(1 for _, telefono in destinatarios if sms.enviar(telefono, cuerpo.message))
        fallidos = len(destinatarios) - enviados
        id_difusion = f"dif_{len(difusiones) + 1}"
        difusiones[id_difusion] = {"broadcast_id": id_difusion, "status": "completado",
                                   "sent": enviados, "failed": fallidos}
        if enviados > 0:
            ahora = _ahora().isoformat()
            incidentes.guardar(_con_difusion(i, ahora))
        return difusiones[id_difusion]

    @router.get("/broadcasts/{difusion_id}")
    def estado_difusion(difusion_id: str, request: Request) -> dict:
        exigir_sesion(request)
        if difusion_id not in difusiones:
            raise HTTPException(status_code=404, detail="Esa difusión no existe")
        return difusiones[difusion_id]

    app.include_router(router)


def _con_difusion(i, ahora: str):
    from dataclasses import replace
    return replace(i, difundido_en=ahora)
