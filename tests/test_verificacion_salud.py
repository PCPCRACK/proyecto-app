"""
tests/test_verificacion_salud.py
===================================
Verificación automática de retos "alto" con datos de salud
(core/verificadores/ + core/motor_puntos.crear_envio_verificado +
POST /comunidades/<id>/retos/<reto_id>/verificar_salud). Cubre tanto
la lógica pura (sin HTTP) como el endpoint completo con JWT.
"""
import pytest

from core.modelo_eventos import ahora_utc
from core.motor_puntos import ReglaNegocioError, crear_envio_verificado
from core.verificadores import obtener_verificador
from core.verificadores.base import METRICAS_CONOCIDAS, VerificacionSaludError
from core.verificadores.health_connect import VerificadorHealthConnect
from tests.factories import agregar_miembro, crear_comunidad_con_admin, crear_tipo_reto, crear_usuario


# --- core/verificadores/ -------------------------------------------------

def test_metricas_conocidas_incluye_pasos_distancia_calorias():
    assert set(METRICAS_CONOCIDAS) == {"pasos", "distancia_km", "calorias"}


def test_obtener_verificador_desconocido_falla():
    with pytest.raises(ValueError):
        obtener_verificador("strava")


def test_health_connect_verifica_bien_cuando_alcanza(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, nivel_confianza="alto", metrica_requerida="pasos", valor_objetivo=10000)

    verificador = VerificadorHealthConnect()
    verificador.verificar(reto, "pasos", 12000)  # no debe levantar nada


def test_health_connect_rechaza_valor_insuficiente(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, nivel_confianza="alto", metrica_requerida="pasos", valor_objetivo=10000)

    verificador = VerificadorHealthConnect()
    with pytest.raises(VerificacionSaludError):
        verificador.verificar(reto, "pasos", 4000)


def test_health_connect_rechaza_metrica_que_no_corresponde(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, nivel_confianza="alto", metrica_requerida="pasos", valor_objetivo=10000)

    verificador = VerificadorHealthConnect()
    with pytest.raises(VerificacionSaludError):
        verificador.verificar(reto, "calorias", 500)


# --- core/motor_puntos.crear_envio_verificado -----------------------------

def test_crear_envio_verificado_queda_aprobado_sin_votos(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, nivel_confianza="alto", metrica_requerida="pasos", valor_objetivo=10000)
    verificador = obtener_verificador("health_connect")

    envio = crear_envio_verificado(admin, reto, verificador, "pasos", 12000)

    assert envio.estado == "aprobado"
    assert envio.foto_url is None
    assert envio.fuente_verificacion == "health_connect"
    assert envio.metrica_reportada == "pasos"
    assert envio.valor_reportado == 12000


def test_crear_envio_verificado_valor_insuficiente_no_crea_envio(app_ctx):
    from core.modelo_eventos import Envio

    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, nivel_confianza="alto", metrica_requerida="pasos", valor_objetivo=10000)
    verificador = obtener_verificador("health_connect")

    with pytest.raises(VerificacionSaludError):
        crear_envio_verificado(admin, reto, verificador, "pasos", 3000)

    assert Envio.query.count() == 0


def test_crear_envio_verificado_respeta_limite_24h(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, nivel_confianza="alto", metrica_requerida="pasos", valor_objetivo=10000)
    verificador = obtener_verificador("health_connect")

    crear_envio_verificado(admin, reto, verificador, "pasos", 12000)

    with pytest.raises(ReglaNegocioError):
        crear_envio_verificado(admin, reto, verificador, "pasos", 15000)


# --- HTTP: crear reto "alto" (api/retos.py) --------------------------------

def _registrar(client, nombre="Ana", email="ana@test.com", password="secreto6"):
    r = client.post("/registro", json={"nombre": nombre, "email": email, "password": password})
    return r.get_json()["data"]["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _crear_comunidad(client, token, nombre="Comunidad salud"):
    r = client.post("/comunidades/crear", json={"nombre": nombre, "tipo": "grupo_codigo"}, headers=_auth(token))
    return r.get_json()["data"]["comunidad"]


def test_crear_reto_alto_requiere_metrica_y_objetivo(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/crear",
        json={"nombre": "10k pasos", "puntos_base": "20", "nivel_confianza": "alto"},
        headers=_auth(token),
    )
    assert r.status_code == 400
    assert "métrica válida" in r.get_json()["error"]


def test_crear_reto_alto_con_metrica_invalida_falla(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/crear",
        json={
            "nombre": "10k pasos", "puntos_base": "20", "nivel_confianza": "alto",
            "metrica_requerida": "sueño", "valor_objetivo": "8",
        },
        headers=_auth(token),
    )
    assert r.status_code == 400


def test_crear_reto_alto_valido_queda_salud_automatica(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/crear",
        json={
            "nombre": "10k pasos", "puntos_base": "20", "nivel_confianza": "alto",
            "metrica_requerida": "pasos", "valor_objetivo": "10000",
        },
        headers=_auth(token),
    )
    body = r.get_json()
    assert r.status_code == 201
    tipo_reto = body["data"]["tipo_reto"]
    assert tipo_reto["metodo_verificacion"] == "salud_automatica"
    assert tipo_reto["metrica_requerida"] == "pasos"
    assert tipo_reto["valor_objetivo"] == 10000


def test_crear_reto_medio_ignora_metrica_y_objetivo(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/crear",
        json={
            "nombre": "Reto normal", "puntos_base": "10", "nivel_confianza": "medio",
            "metrica_requerida": "pasos", "valor_objetivo": "10000",
        },
        headers=_auth(token),
    )
    tipo_reto = r.get_json()["data"]["tipo_reto"]
    assert tipo_reto["metodo_verificacion"] == "votacion"
    assert tipo_reto["metrica_requerida"] is None
    assert tipo_reto["valor_objetivo"] is None


# --- HTTP: POST verificar_salud (api/envios.py) ----------------------------

def _crear_reto_alto(client, token, comunidad_id, metrica="pasos", objetivo=10000):
    r = client.post(
        f"/comunidades/{comunidad_id}/retos/crear",
        json={
            "nombre": "Reto salud", "puntos_base": "20", "nivel_confianza": "alto",
            "metrica_requerida": metrica, "valor_objetivo": str(objetivo),
        },
        headers=_auth(token),
    )
    return r.get_json()["data"]["tipo_reto"]


def test_verificar_salud_aprueba_de_una_sin_votacion(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)
    reto = _crear_reto_alto(client, token, comunidad["id"])

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 12000, "fecha": ahora_utc().isoformat()},
        headers=_auth(token),
    )
    body = r.get_json()
    assert r.status_code == 201
    assert body["data"]["envio"]["estado"] == "aprobado"
    assert body["data"]["envio"]["fuente_verificacion"] == "health_connect"
    assert body["data"]["envio"]["foto_url"] is None


def test_verificar_salud_valor_insuficiente_falla(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)
    reto = _crear_reto_alto(client, token, comunidad["id"])

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 3000},
        headers=_auth(token),
    )
    assert r.status_code == 400


def test_verificar_salud_en_reto_de_votacion_falla(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)
    r_reto = client.post(
        f"/comunidades/{comunidad['id']}/retos/crear",
        json={"nombre": "Reto normal", "puntos_base": "10", "nivel_confianza": "medio"},
        headers=_auth(token),
    )
    reto = r_reto.get_json()["data"]["tipo_reto"]

    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 12000},
        headers=_auth(token),
    )
    assert r.status_code == 400
    assert "no tiene verificación automática" in r.get_json()["error"].lower()


def test_verificar_salud_no_miembro_falla(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad(client, token_ana)
    reto = _crear_reto_alto(client, token_ana, comunidad["id"])

    token_beto = _registrar(client, "Beto", "beto@test.com")
    r = client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 12000},
        headers=_auth(token_beto),
    )
    assert r.status_code == 403


def test_verificar_salud_respeta_limite_24h_por_http(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)
    reto = _crear_reto_alto(client, token, comunidad["id"])

    r1 = client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 12000},
        headers=_auth(token),
    )
    assert r1.status_code == 201

    r2 = client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 15000},
        headers=_auth(token),
    )
    assert r2.status_code == 400
    assert "últimas 24h" in r2.get_json()["error"]


def test_verificar_salud_suma_puntos_al_ranking_en_vivo(client):
    token = _registrar(client)
    comunidad = _crear_comunidad(client, token)
    reto = _crear_reto_alto(client, token, comunidad["id"], objetivo=10000)

    client.post(
        f"/comunidades/{comunidad['id']}/retos/{reto['id']}/verificar_salud",
        json={"metrica": "pasos", "valor": 12000},
        headers=_auth(token),
    )

    r_detalle = client.get(f"/comunidades/{comunidad['id']}", headers=_auth(token))
    ranking = r_detalle.get_json()["data"]["ranking"]
    puntos = next(f["puntos"] for f in ranking if f["usuario"]["nombre"] == "Ana")
    assert puntos == 20  # puntos_base del reto, acreditados sin votación
