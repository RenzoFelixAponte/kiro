from alertas.aplicacion.mensajes import MAX_CARACTERES, es_valido, plantilla, redactar_sms
from alertas.infraestructura.ia_mensajes import modelo_desde_entorno


class ModeloFalso:
    def __init__(self, respuesta):
        self.respuesta = respuesta

    def completar(self, instruccion):
        return self.respuesta


def test_sin_modelo_usa_la_plantilla_con_nivel_real():
    s = redactar_sms("Huaico", "Ayabaca", "alerta", None)
    assert s.origen == "plantilla"
    assert "ALERTA" in s.texto and "EMERGENCIA" not in s.texto
    assert "[" not in s.texto and len(s.texto) <= MAX_CARACTERES


def test_la_ia_describe_la_situacion_y_la_seguridad_es_fija():
    s = redactar_sms("Huaico", "Ayabaca", "alerta", ModeloFalso("agua turbia cerca del puente"))
    assert s.origen == "ia"
    assert s.texto == "QUEBRADA ALERTA: ALERTA agua turbia cerca del puente. Aleje del cauce y suba a zona alta. Siga a las autoridades."


def test_ia_con_corchetes_o_campos_vacios_cae_a_plantilla():
    s = redactar_sms("Huaico", "Ayabaca", "alerta", ModeloFalso("refugio [nombre]"))
    assert s.origen == "plantilla"


def test_ia_que_inventa_otro_nivel_cae_a_plantilla():
    s = redactar_sms("Huaico", "Ayabaca", "alerta", ModeloFalso("EMERGENCIA cerca del puente"))
    assert s.origen == "plantilla"


def test_ia_que_da_consejos_cae_a_plantilla():
    s = redactar_sms("Huaico", "Ayabaca", "alerta", ModeloFalso("no consumir agua de la quebrada"))
    assert s.origen == "plantilla"
    assert "consumir" not in s.texto


def test_ia_demasiado_larga_cae_a_plantilla():
    assert redactar_sms("Huaico", "Ayabaca", "alerta", ModeloFalso("x" * 80)).origen == "plantilla"
    assert not es_valido("QUEBRADA ALERTA: " + "x" * MAX_CARACTERES, "alerta")
    assert not es_valido("QUEBRADA ALERTA: evacúe la quebrada", "alerta")


def test_fallo_del_modelo_cae_a_plantilla():
    assert redactar_sms("Huaico", "Ayabaca", "alerta", ModeloFalso(None)).origen == "plantilla"


def test_plantilla_sin_acentos_y_en_limite():
    texto = plantilla("Inundación", "Veintiséis de Octubre", "emergencia")
    assert texto.isascii() and len(texto) <= MAX_CARACTERES


def test_sin_clave_no_hay_modelo(monkeypatch):
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    assert modelo_desde_entorno() is None


def test_con_clave_el_modelo_se_crea(monkeypatch):
    monkeypatch.setenv("NVIDIA_API_KEY", "clave-de-prueba")
    assert modelo_desde_entorno() is not None
