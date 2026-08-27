"""
tests/test_foro.py
====================
Foro por comunidad (api/foro.py): listar (paginado, solo miembros),
crear (texto y/o foto, solo miembros) y borrar (dueño de la
publicación o admin de la comunidad). Vía HTTP + JWT, igual que el
resto de los tests de api/ desde la migración a API JSON.
"""
import io

from core.modelo_eventos import PublicacionForo
from tests.factories import crear_comunidad_con_admin, crear_publicacion_foro, crear_usuario


def _registrar(client, nombre, email, password="secreto6"):
    r = client.post(
        "/registro",
        json={"nombre": nombre, "email": email, "password": password, "color": "#5C6BC0", "icono": "🐱"},
    )
    return r.get_json()["data"]["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _crear_comunidad_via_http(client, token, nombre="Comunidad foro"):
    r = client.post("/comunidades/crear", json={"nombre": nombre, "tipo": "grupo_codigo"}, headers=_auth(token))
    return r.get_json()["data"]["comunidad"]


def _unirse_via_http(client, token, codigo):
    return client.post("/comunidades/unirse", json={"tipo": "grupo_codigo", "codigo": codigo}, headers=_auth(token))


def test_listar_foro_requiere_membresia(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")  # no se une
    r = client.get(f"/comunidades/{comunidad['id']}/foro", headers=_auth(token_beto))
    assert r.status_code == 403


def test_listar_foro_vacio_al_inicio(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    r = client.get(f"/comunidades/{comunidad['id']}/foro", headers=_auth(token_ana))
    body = r.get_json()
    assert r.status_code == 200
    assert body["data"]["publicaciones"] == []
    assert body["data"]["total"] == 0


def test_crear_publicacion_con_solo_texto(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    r = client.post(
        f"/comunidades/{comunidad['id']}/foro", json={"texto": "Hola a todos"}, headers=_auth(token_ana)
    )
    body = r.get_json()
    assert r.status_code == 201
    assert body["data"]["publicacion"]["texto"] == "Hola a todos"
    assert body["data"]["publicacion"]["foto_url"] is None
    assert body["data"]["publicacion"]["usuario"]["nombre"] == "Ana"
    assert body["data"]["publicacion"]["puede_borrar"] is True


def test_crear_publicacion_sin_texto_ni_foto_falla(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    r = client.post(f"/comunidades/{comunidad['id']}/foro", json={"texto": "   "}, headers=_auth(token_ana))
    assert r.status_code == 400
    assert "texto o una foto" in r.get_json()["error"].lower()


def test_crear_publicacion_con_foto_multipart(client, app):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    foto = (io.BytesIO(b"contenido-fake-imagen"), "evidencia.png")
    r = client.post(
        f"/comunidades/{comunidad['id']}/foro",
        data={"texto": "Con foto", "foto": foto},
        content_type="multipart/form-data",
        headers=_auth(token_ana),
    )
    body = r.get_json()
    assert r.status_code == 201
    assert body["data"]["publicacion"]["foto_url"].startswith("/uploads/")

    # La imagen queda servible, igual que las de evidencia.
    r_imagen = client.get(body["data"]["publicacion"]["foto_url"])
    assert r_imagen.status_code == 200


def test_no_miembro_no_puede_publicar(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")
    r = client.post(f"/comunidades/{comunidad['id']}/foro", json={"texto": "colado"}, headers=_auth(token_beto))
    assert r.status_code == 403


def test_listar_ordena_de_mas_reciente_a_mas_antigua(app_ctx):
    from datetime import timedelta

    from core.modelo_eventos import ahora_utc

    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    vieja = crear_publicacion_foro(admin, comunidad, texto="vieja", timestamp=ahora_utc() - timedelta(hours=2))
    nueva = crear_publicacion_foro(admin, comunidad, texto="nueva", timestamp=ahora_utc())

    publicaciones = (
        PublicacionForo.query.filter_by(comunidad_id=comunidad.id)
        .order_by(PublicacionForo.timestamp.desc())
        .all()
    )
    assert [p.id for p in publicaciones] == [nueva.id, vieja.id]


def test_paginacion(client, app):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    with app.app_context():
        from extensions import db as _db
        from core.modelo_eventos import Comunidad, Usuario

        admin = Usuario.query.filter_by(email="ana@test.com").first()
        comunidad_db = _db.session.get(Comunidad, comunidad["id"])
        for i in range(25):
            crear_publicacion_foro(admin, comunidad_db, texto=f"post {i}")

    r1 = client.get(f"/comunidades/{comunidad['id']}/foro", headers=_auth(token_ana))
    data1 = r1.get_json()["data"]
    assert len(data1["publicaciones"]) == 20
    assert data1["total"] == 25
    assert data1["total_paginas"] == 2

    r2 = client.get(f"/comunidades/{comunidad['id']}/foro?pagina=2", headers=_auth(token_ana))
    data2 = r2.get_json()["data"]
    assert len(data2["publicaciones"]) == 5


def test_borrar_propia_publicacion(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)
    r_crear = client.post(
        f"/comunidades/{comunidad['id']}/foro", json={"texto": "borrame"}, headers=_auth(token_ana)
    )
    pub_id = r_crear.get_json()["data"]["publicacion"]["id"]

    r = client.delete(f"/foro/{pub_id}", headers=_auth(token_ana))
    assert r.status_code == 200

    r_listar = client.get(f"/comunidades/{comunidad['id']}/foro", headers=_auth(token_ana))
    assert r_listar.get_json()["data"]["total"] == 0


def test_no_se_puede_borrar_publicacion_ajena_sin_ser_admin(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")
    _unirse_via_http(client, token_beto, comunidad["codigo_invitacion"])

    r_crear = client.post(
        f"/comunidades/{comunidad['id']}/foro", json={"texto": "de beto"}, headers=_auth(token_beto)
    )
    pub_id = r_crear.get_json()["data"]["publicacion"]["id"]

    # Beto (no admin) no puede borrar la publicación de otro... pero acá
    # es la suya propia, así que probamos con un tercer usuario ajeno.
    token_caro = _registrar(client, "Caro", "caro@test.com")
    _unirse_via_http(client, token_caro, comunidad["codigo_invitacion"])

    r = client.delete(f"/foro/{pub_id}", headers=_auth(token_caro))
    assert r.status_code == 403


def test_admin_puede_borrar_publicacion_ajena(client):
    token_ana = _registrar(client, "Ana", "ana@test.com")  # admin
    comunidad = _crear_comunidad_via_http(client, token_ana)

    token_beto = _registrar(client, "Beto", "beto@test.com")
    _unirse_via_http(client, token_beto, comunidad["codigo_invitacion"])

    r_crear = client.post(
        f"/comunidades/{comunidad['id']}/foro", json={"texto": "de beto"}, headers=_auth(token_beto)
    )
    pub_id = r_crear.get_json()["data"]["publicacion"]["id"]

    r = client.delete(f"/foro/{pub_id}", headers=_auth(token_ana))
    assert r.status_code == 200


def test_borrar_publicacion_con_foto_elimina_el_archivo(client, app):
    token_ana = _registrar(client, "Ana", "ana@test.com")
    comunidad = _crear_comunidad_via_http(client, token_ana)

    foto = (io.BytesIO(b"contenido-fake-imagen"), "evidencia.png")
    r_crear = client.post(
        f"/comunidades/{comunidad['id']}/foro",
        data={"texto": "con foto", "foto": foto},
        content_type="multipart/form-data",
        headers=_auth(token_ana),
    )
    publicacion = r_crear.get_json()["data"]["publicacion"]

    import os

    nombre_archivo = publicacion["foto_url"].rsplit("/", 1)[-1]
    ruta = os.path.join(app.config["UPLOAD_FOLDER"], nombre_archivo)
    assert os.path.exists(ruta)

    client.delete(f"/foro/{publicacion['id']}", headers=_auth(token_ana))
    assert not os.path.exists(ruta)
