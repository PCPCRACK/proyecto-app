"""
tests/test_comunidades_http.py
=================================
Flujo de crear/unirse a una comunidad geográfica vía la API JSON
(api/comunidades.py), autenticado con JWT (header Authorization:
Bearer <token>, no sesión/cookies) — y la garantía de privacidad más
importante del punto: la dirección declarada al unirse nunca debe
aparecer en ninguna respuesta, ni siquiera para el admin de la
comunidad.

También cubre el bug reportado del auto-refresh de comunidad_detalle.html
(plantilla de dashboard/, ya no parte de la API): el <meta
http-equiv="refresh"> que existe para refrescar la página sola
mientras se cierra una temporada en background NO debe aparecer salvo
que la temporada esté literalmente en estado "cerrando" — si aparece
siempre, recarga la página a mitad de cualquier formulario en uso.
Como dashboard/ ya no es el camino principal (la API es JSON), esta
prueba renderiza la plantilla directamente en vez de pasar por HTTP.
"""
from extensions import db


def _registrar(client, nombre, email, password="secreto6"):
    r = client.post(
        "/registro",
        json={"nombre": nombre, "email": email, "password": password, "color": "#5C6BC0", "icono": "🐱"},
    )
    return r.get_json()["data"]["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _crear_zona(client, token, nombre="Chapinero Alto", codigo_postal="110221"):
    return client.post(
        "/comunidades/crear",
        json={"nombre": nombre, "tipo": "zona_geografica", "codigo_postal": codigo_postal},
        headers=_auth(token),
    )


def test_crear_comunidad_geografica_por_api(client):
    token = _registrar(client, "Ana", "ana@test.com")
    r = _crear_zona(client, token)
    body = r.get_json()

    assert r.status_code == 201
    assert body["data"]["comunidad"]["nombre"] == "Chapinero Alto"
    assert body["data"]["comunidad"]["tipo"] == "zona_geografica"
    assert body["data"]["comunidad"]["codigo_invitacion"] == "110221"


def test_crear_comunidad_geografica_codigo_postal_invalido(client):
    token = _registrar(client, "Ana", "ana@test.com")
    r = client.post(
        "/comunidades/crear",
        json={"nombre": "Zona rara", "tipo": "zona_geografica", "codigo_postal": "no-es-un-numero"},
        headers=_auth(token),
    )
    assert r.status_code == 400
    assert "código postal" in r.get_json()["error"].lower()


def test_unirse_a_zona_geografica_con_codigo_correcto(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    _crear_zona(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")
    r = client.post(
        "/comunidades/unirse",
        json={"tipo": "zona_geografica", "codigo_postal": "110221", "direccion": "Calle 45 #12-30"},
        headers=_auth(token_beto),
    )
    body = r.get_json()
    assert r.status_code == 200
    assert body["data"]["comunidad"]["nombre"] == "Chapinero Alto"


def test_unirse_a_zona_geografica_sin_direccion_falla(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    _crear_zona(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")
    r = client.post(
        "/comunidades/unirse",
        json={"tipo": "zona_geografica", "codigo_postal": "110221", "direccion": ""},
        headers=_auth(token_beto),
    )
    assert r.status_code == 400
    assert "escribí tu dirección" in r.get_json()["error"].lower()


def test_unirse_a_zona_geografica_con_codigo_postal_incorrecto(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    _crear_zona(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")
    r = client.post(
        "/comunidades/unirse",
        json={"tipo": "zona_geografica", "codigo_postal": "999999", "direccion": "Calle falsa 123"},
        headers=_auth(token_beto),
    )
    assert r.status_code == 404
    assert "no existe ninguna zona registrada" in r.get_json()["error"].lower()


def test_direccion_nunca_aparece_en_la_respuesta_del_detalle(client):
    """La garantía de privacidad central del punto 3: la dirección
    autodeclarada se usa solo para verificar el código postal y nunca
    debe filtrarse en ninguna respuesta de la API, ni siquiera la que
    ve el admin de la comunidad."""
    token_ana = _registrar(client, "Ana", "ana@test.com")
    r_crear = _crear_zona(client, token_ana)
    comunidad_id = r_crear.get_json()["data"]["comunidad"]["id"]

    direccion_secreta = "Carrera 7 #123-45, Apto 601, Bogotá"
    token_beto = _registrar(client, "Beto", "beto@test.com")
    client.post(
        "/comunidades/unirse",
        json={"tipo": "zona_geografica", "codigo_postal": "110221", "direccion": direccion_secreta},
        headers=_auth(token_beto),
    )

    # Ana (admin) mira el detalle de la comunidad: la respuesta más
    # "privilegiada" que existe en la API para ver miembros.
    r_detalle = client.get(f"/comunidades/{comunidad_id}", headers=_auth(token_ana))
    texto_crudo = r_detalle.get_data(as_text=True)

    assert "Beto" in texto_crudo  # el miembro sí se ve
    assert direccion_secreta not in texto_crudo
    assert "Carrera 7" not in texto_crudo
    assert "datos_extra" not in texto_crudo  # ni siquiera la clave interna se filtra


def _crear_admin_y_comunidad():
    """Setup directo contra la BD (sin HTTP) para las pruebas de
    renderizado de comunidad_detalle.html — esa plantilla ya no es
    parte de la API, pero sigue viva en dashboard/ y el bug del
    auto-refresh se probó ahí, no vale la pena reescribir el flujo."""
    from tests.factories import crear_comunidad_con_admin, crear_usuario

    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin, nombre="Test")
    return admin, comunidad


def test_auto_refresh_no_aparece_mientras_la_temporada_esta_activa(app):
    from flask import render_template
    from core.temporadas import obtener_temporada_activa
    from core.motor_puntos import calcular_ranking_temporada
    from core.modelo_eventos import MembresiaComunidad

    with app.test_request_context():
        admin, comunidad = _crear_admin_y_comunidad()
        temporada = obtener_temporada_activa(comunidad.id)
        ranking = calcular_ranking_temporada(comunidad.id, temporada.fecha_inicio, temporada.fecha_fin)
        membresia = MembresiaComunidad.query.filter_by(usuario_id=admin.id, comunidad_id=comunidad.id).first()

        html = render_template(
            "comunidad_detalle.html",
            comunidad=comunidad, membresia=membresia, temporada=temporada, ranking=ranking,
            envios_pendientes=[], temporadas_cerradas=[],
        )
        assert 'http-equiv="refresh"' not in html


def test_auto_refresh_aparece_solo_mientras_la_temporada_esta_cerrando(app):
    from flask import render_template
    from core.temporadas import obtener_temporada_activa
    from core.motor_puntos import calcular_ranking_temporada
    from core.modelo_eventos import MembresiaComunidad

    with app.test_request_context():
        admin, comunidad = _crear_admin_y_comunidad()
        temporada = obtener_temporada_activa(comunidad.id)
        temporada.estado = "cerrando"
        db.session.commit()

        ranking = calcular_ranking_temporada(comunidad.id, temporada.fecha_inicio, temporada.fecha_fin)
        membresia = MembresiaComunidad.query.filter_by(usuario_id=admin.id, comunidad_id=comunidad.id).first()

        html = render_template(
            "comunidad_detalle.html",
            comunidad=comunidad, membresia=membresia, temporada=temporada, ranking=ranking,
            envios_pendientes=[], temporadas_cerradas=[],
        )
        assert 'http-equiv="refresh" content="3"' in html
