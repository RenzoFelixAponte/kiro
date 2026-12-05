from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from alertas.infraestructura.memoria import RepositorioVecinosMemoria
from alertas.interfaces.http import crear_app

# Punto de prueba dentro de la zona de Ayabaca (dato de zonas_piura.json). Teléfonos de prueba, no reales.
LAT, LON = -4.64269, -79.71761


@pytest.fixture
def cliente():
    vecinos = RepositorioVecinosMemoria()
    for n in range(1, 4):
        vecinos.registrar(f"v{n}", f"90000000{n}", "Ayabaca")
    vecinos.registrar("otro", "900000009", "Piura")  # otro distrito: no recibe la alerta de Ayabaca
    return TestClient(crear_app(vecinos=vecinos, intervalo_s=0))


def _login(cliente, telefono):
    pedido = cliente.post("/auth/otp/request", json={"phone": telefono}).json()
    r = cliente.post("/auth/otp/verify", json={"request_id": pedido["request_id"], "code": "123456"})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _foto(cliente, cabecera, punto="pc_test", signal="barro"):
    return cliente.post("/photos", headers=cabecera, json={
        "point_id": punto, "target": "quebrada", "signal": signal, "lat": LAT, "lon": LON,
        "taken_at": datetime.now(timezone.utc).isoformat()})


def test_tres_vecinos_distintos_crean_el_incidente(cliente):
    cabeceras = [_login(cliente, f"90000000{n}") for n in range(1, 4)]
    r1 = _foto(cliente, cabeceras[0])
    r2 = _foto(cliente, cabeceras[1])
    assert r1.json()["brigade_notified"] is False and r2.json()["brigade_notified"] is False
    r3 = _foto(cliente, cabeceras[2])
    assert r3.json()["brigade_notified"] is True
    assert r3.json()["point"]["level"] == "alerta"

    incidentes = cliente.get("/incidentes").json()
    assert len(incidentes) == 1
    assert incidentes[0]["origen"] == "vecinos"
    assert incidentes[0]["distrito"] == "Ayabaca"


def test_el_mismo_vecino_no_cuenta_tres_veces(cliente):
    cabecera = _login(cliente, "900000001")
    for _ in range(3):
        _foto(cliente, cabecera)
    assert cliente.get("/incidentes").json() == []


def test_foto_sin_senal_de_agua_no_cuenta(cliente):
    cabeceras = [_login(cliente, f"90000000{n}") for n in range(1, 4)]
    for cabecera in cabeceras:
        _foto(cliente, cabecera, signal="normal")
    assert cliente.get("/incidentes").json() == []


def test_tablero_y_ranking_reflejan_el_incidente(cliente):
    cabeceras = [_login(cliente, f"90000000{n}") for n in range(1, 4)]
    for cabecera in cabeceras:
        _foto(cliente, cabecera)
    cabecera = cabeceras[0]
    resumen = cliente.get("/dashboard/summary", headers=cabecera).json()
    assert resumen["points_alert"] == 1
    assert resumen["photos_today"] == 3
    assert resumen["avg_response_min"] is None  # aún no se difundió

    ranking = cliente.get("/dashboard/ranking", headers=cabecera).json()
    assert len(ranking) == 1
    assert ranking[0]["has_brigade"] is False
    assert "INGEMMET" in ranking[0]["why"]


def test_paneles_exigen_sesion(cliente):
    assert cliente.get("/dashboard/summary").status_code == 401


def test_difusion_exige_confirmacion_y_llega_solo_al_distrito(cliente):
    cabeceras = [_login(cliente, f"90000000{n}") for n in range(1, 4)]
    for cabecera in cabeceras:
        _foto(cliente, cabecera)
    punto = cliente.get("/incidentes").json()[0]["id"]
    cabecera = cabeceras[0]
    texto = "Huaico en Ayabaca, evite la quebrada"

    vista = cliente.post(f"/incidents/{punto}/broadcast/preview", headers=cabecera,
                         json={"audience": ["vecinos_radio"], "message": texto}).json()
    assert vista["recipients"]["vecinos_radio"] == 3
    assert vista["segments_per_sms"] == 1

    assert cliente.post(f"/incidents/{punto}/broadcast", headers=cabecera,
                        json={"audience": ["vecinos_radio"], "message": texto}).status_code == 422

    envio = cliente.post(f"/incidents/{punto}/broadcast", headers=cabecera,
                         json={"audience": ["vecinos_radio"], "message": texto, "confirm": True}).json()
    assert envio["status"] == "completado"
    assert envio["sent"] == 3
    mensajes = cliente.get("/mensajes-simulados").json()
    assert sorted(m["telefono"] for m in mensajes) == ["900000001", "900000002", "900000003"]
    assert all(m["texto"] == texto for m in mensajes)

    estado = cliente.get(f"/broadcasts/{envio['broadcast_id']}", headers=cabecera).json()
    assert estado["sent"] == 3
    resumen = cliente.get("/dashboard/summary", headers=cabecera).json()
    assert resumen["avg_response_min"] is not None  # ya hay tiempo medido: primera foto → difusión


def test_asignacion_y_casos_de_brigada(cliente):
    cabeceras = [_login(cliente, f"90000000{n}") for n in range(1, 4)]
    for cabecera in cabeceras:
        _foto(cliente, cabecera)
    punto = cliente.get("/incidentes").json()[0]["id"]
    cabecera = cabeceras[0]

    asignacion = cliente.post("/assignments", headers=cabecera,
                              json={"point_id": str(punto), "brigade_id": "brigada_1"}).json()["assignment_id"]
    casos = cliente.get("/brigade/cases", headers=cabecera).json()
    assert casos[0]["assignment_id"] == asignacion
    assert casos[0]["reports"] == 3

    assert cliente.patch(f"/assignments/{asignacion}", headers=cabecera, json={"status": "en_camino"}).status_code == 200
    resumen = cliente.get("/dashboard/summary", headers=cabecera).json()
    assert resumen["brigades_active"] == 1
    assert cliente.patch(f"/assignments/{asignacion}", headers=cabecera, json={"status": "raro"}).status_code == 422


def test_impacto_sin_censo_es_null_y_la_ruta_se_marca_aproximada(cliente):
    cabecera = _login(cliente, "900000001")
    _foto(cliente, cabecera)  # una sola foto no crea incidente: creamos uno reportado por brigada
    creado = cliente.post("/incidentes", json={"tipo": "Huaico", "distrito": "Ayabaca", "lat": LAT, "lon": LON}).json()
    punto = str(creado["id"])

    impacto = cliente.get(f"/points/{punto}/impact", headers=cabecera).json()
    assert impacto["families"] is None and impacto["people"] is None

    ruta = cliente.get(f"/points/{punto}/routes", headers=cabecera, params={"from_lat": LAT + 0.01, "from_lon": LON}).json()
    assert ruta[0]["via"].startswith("Línea recta")
    assert ruta[0]["distance_m"] > 0
    assert ruta[0]["warnings"]


def test_punto_inexistente_responde_404(cliente):
    cabecera = _login(cliente, "900000001")
    assert cliente.get("/points/999", headers=cabecera).status_code == 404


def test_vecino_que_acepta_sms_en_su_perfil_recibe_la_difusion():
    c = TestClient(crear_app(intervalo_s=0))  # lista de vecinos vacía: nadie consintió todavía
    cabecera = _login(c, "900000042")
    perfil = c.post("/me/profile", headers=cabecera, json={
        "name": "Rosa Vecina", "role": "vecino", "district": "Ayabaca", "sms_alerts": True})
    assert perfil.status_code == 200

    otro = _login(c, "900000043")
    c.post("/me/profile", headers=otro, json={"name": "Luis Sin SMS", "role": "vecino", "district": "Ayabaca", "sms_alerts": False})

    for n in range(1, 4):
        cabecera_n = _login(c, f"90000005{n}")
        c.post("/me/profile", headers=cabecera_n, json={"name": f"Vecino {n}", "role": "vecino", "district": "Ayabaca", "sms_alerts": True})
        _foto(c, cabecera_n)
    punto = c.get("/incidentes").json()[0]["id"]
    envio = c.post(f"/incidents/{punto}/broadcast", headers=cabecera, json={
        "audience": ["vecinos_radio"], "message": "Huaico en Ayabaca", "confirm": True}).json()
    assert envio["sent"] == 4  # Rosa + tres vecinos que tomaron el caso; Luis no aceptó SMS
    telefonos = sorted(m["telefono"] for m in c.get("/mensajes-simulados").json())
    assert "900000043" not in telefonos
    assert "900000042" in telefonos


def test_difusion_llega_por_radio_y_no_por_etiqueta_de_distrito():
    c = TestClient(crear_app(intervalo_s=0))
    # Vecina en Castilla pero cerca del caso de Ayabaca (dentro de 2 km): sí recibe.
    cerca = _login(c, "900000061")
    c.post("/me/profile", headers=cerca, json={"name": "Cerca", "role": "vecino", "district": "Castilla",
                                               "lat": LAT + 0.005, "lon": LON, "sms_alerts": True})
    # Vecina con distrito Ayabaca pero lejos (en Piura, a decenas de km): no recibe.
    lejos = _login(c, "900000062")
    c.post("/me/profile", headers=lejos, json={"name": "Lejos", "role": "vecino", "district": "Ayabaca",
                                               "lat": -5.19, "lon": -80.61, "sms_alerts": True})
    for n in range(1, 4):
        cab = _login(c, f"90000007{n}")
        c.post("/me/profile", headers=cab, json={"name": f"V{n}", "role": "vecino", "district": "Ayabaca", "sms_alerts": True})
        _foto(c, cab)
    punto = c.get("/incidentes").json()[0]["id"]
    envio = c.post(f"/incidents/{punto}/broadcast", headers=cerca, json={
        "audience": ["vecinos_radio"], "message": "Huaico cerca de Ayabaca", "confirm": True}).json()
    telefonos = [m["telefono"] for m in c.get("/mensajes-simulados").json()]
    assert "900000061" in telefonos
    assert "900000062" not in telefonos
    assert envio["sent"] == 4
