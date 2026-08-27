"""
tests/test_auth.py
====================
Rutas de api/auth.py como API JSON: validaciones de registro/login,
emisión de JWT, y los flujos de verificación de email y recuperación
de contraseña (tokens firmados de core/emails.py, "enviados" en modo
consola). Las rutas protegidas se prueban mandando el access_token en
el header Authorization: Bearer <token>, no con sesión/cookies.
"""
from core.emails import SALT_RESET_PASSWORD, SALT_VERIFICACION_EMAIL, generar_token
from core.modelo_eventos import Usuario


def _registrar(client, nombre="Ana", email="ana@test.com", password="secreto6"):
    return client.post(
        "/registro",
        json={"nombre": nombre, "email": email, "password": password, "color": "#5C6BC0", "icono": "🐱"},
    )


def _token(respuesta) -> str:
    return respuesta.get_json()["data"]["access_token"]


def _auth_header(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_registro_exitoso_devuelve_token_y_usuario_no_verificado(client, app):
    r = _registrar(client)
    body = r.get_json()

    assert r.status_code == 201
    assert body["ok"] is True
    assert "access_token" in body["data"]
    assert body["data"]["usuario"]["email"] == "ana@test.com"
    assert body["data"]["usuario"]["email_verificado"] is False

    with app.app_context():
        usuario = Usuario.query.filter_by(email="ana@test.com").first()
        assert usuario is not None
        assert usuario.email_verificado is False


def test_registro_password_corta_falla(client):
    r = _registrar(client, password="123")
    body = r.get_json()
    assert r.status_code == 400
    assert body["ok"] is False
    assert "al menos 6 caracteres" in body["error"]


def test_registro_email_duplicado_falla(client):
    _registrar(client, email="dup@test.com")
    r = _registrar(client, nombre="Otro", email="dup@test.com")
    body = r.get_json()
    assert r.status_code == 400
    assert "Ya existe una cuenta con ese email" in body["error"]


def test_login_credenciales_incorrectas(client):
    _registrar(client, email="ana@test.com", password="secreto6")
    r = client.post("/login", json={"email": "ana@test.com", "password": "mala"})
    body = r.get_json()
    assert r.status_code == 401
    assert body["ok"] is False
    assert "incorrectos" in body["error"].lower()


def test_login_correcto_devuelve_token(client):
    _registrar(client, email="ana@test.com", password="secreto6")
    r = client.post("/login", json={"email": "ana@test.com", "password": "secreto6"})
    body = r.get_json()
    assert r.status_code == 200
    assert body["ok"] is True
    assert body["data"]["access_token"]
    assert body["data"]["usuario"]["email"] == "ana@test.com"


def test_perfil_actual_sin_token_falla(client):
    r = client.get("/perfil-actual")
    body = r.get_json()
    assert r.status_code == 401
    assert body["ok"] is False


def test_perfil_actual_con_token_valido(client):
    r = _registrar(client, email="ana@test.com")
    token = _token(r)

    r2 = client.get("/perfil-actual", headers=_auth_header(token))
    body = r2.get_json()
    assert r2.status_code == 200
    assert body["data"]["usuario"]["email"] == "ana@test.com"


def test_verificar_email_con_token_valido(client, app):
    _registrar(client, email="ana@test.com")
    with app.app_context():
        token = generar_token("ana@test.com", salt=SALT_VERIFICACION_EMAIL)

    r = client.get(f"/verificar-email/{token}")
    body = r.get_json()
    assert r.status_code == 200
    assert body["ok"] is True

    with app.app_context():
        usuario = Usuario.query.filter_by(email="ana@test.com").first()
        assert usuario.email_verificado is True


def test_verificar_email_con_token_invalido(client):
    r = client.get("/verificar-email/esto-no-es-un-token-valido")
    body = r.get_json()
    assert r.status_code == 400
    assert body["ok"] is False


def test_verificar_email_con_token_de_otro_proposito_falla(client, app):
    """Un token de reset de contraseña no debe servir para verificar
    email (los salts separan el propósito de cada token)."""
    _registrar(client, email="ana@test.com")
    with app.app_context():
        token_reset = generar_token("ana@test.com", salt=SALT_RESET_PASSWORD)

    r = client.get(f"/verificar-email/{token_reset}")
    assert r.status_code == 400

    with app.app_context():
        usuario = Usuario.query.filter_by(email="ana@test.com").first()
        assert usuario.email_verificado is False


def test_reenviar_verificacion_requiere_token(client):
    r = client.post("/reenviar-verificacion")
    assert r.status_code == 401


def test_reenviar_verificacion_con_token(client):
    r = _registrar(client, email="ana@test.com")
    token = _token(r)

    r2 = client.post("/reenviar-verificacion", headers=_auth_header(token))
    body = r2.get_json()
    assert r2.status_code == 200
    assert "reenviamos" in body["data"]["mensaje"].lower()


def test_olvidaste_password_da_mensaje_generico_exista_o_no_el_email(client):
    _registrar(client, email="ana@test.com")

    r_existe = client.post("/olvidaste-password", json={"email": "ana@test.com"})
    r_no_existe = client.post("/olvidaste-password", json={"email": "nadie@test.com"})

    mensaje = "te enviamos instrucciones"
    assert mensaje in r_existe.get_json()["data"]["mensaje"].lower()
    assert mensaje in r_no_existe.get_json()["data"]["mensaje"].lower()


def test_resetear_password_con_token_valido_cambia_la_contrasena(client, app):
    _registrar(client, email="ana@test.com", password="viejaClave1")
    with app.app_context():
        token = generar_token("ana@test.com", salt=SALT_RESET_PASSWORD)

    r = client.post(f"/resetear-password/{token}", json={"password": "nuevaClave1"})
    assert r.status_code == 200
    assert "actualizada" in r.get_json()["data"]["mensaje"].lower()

    r_login_vieja = client.post("/login", json={"email": "ana@test.com", "password": "viejaClave1"})
    assert r_login_vieja.status_code == 401

    r_login_nueva = client.post("/login", json={"email": "ana@test.com", "password": "nuevaClave1"})
    assert r_login_nueva.status_code == 200


def test_resetear_password_con_token_invalido_falla(client):
    r = client.post("/resetear-password/token-invalido", json={"password": "nuevaClave1"})
    body = r.get_json()
    assert r.status_code == 400
    assert body["ok"] is False


def test_resetear_password_muy_corta_no_cambia_nada(client, app):
    _registrar(client, email="ana@test.com", password="viejaClave1")
    with app.app_context():
        token = generar_token("ana@test.com", salt=SALT_RESET_PASSWORD)

    r = client.post(f"/resetear-password/{token}", json={"password": "abc"})
    assert r.status_code == 400
    assert "al menos 6 caracteres" in r.get_json()["error"]

    r_login = client.post("/login", json={"email": "ana@test.com", "password": "viejaClave1"})
    assert r_login.status_code == 200
