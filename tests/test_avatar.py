"""
tests/test_avatar.py
======================
Sistema de avatar por capas: validación/fusión de config
(core/avatar.py) y el endpoint PATCH /perfil/avatar (api/perfil.py) —
actualización parcial, rechazo de categorías/valores inválidos, y
migración silenciosa de cuentas con el formato viejo (color+ícono).
"""
from core.avatar import AVATAR_POR_DEFECTO, avatar_config_valida, fusionar_avatar_config


def _registrar(client, nombre="Ana", email="ana@test.com", password="secreto6"):
    r = client.post("/registro", json={"nombre": nombre, "email": email, "password": password})
    return r.get_json()["data"]["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


# --- core/avatar.py ----------------------------------------------------

def test_avatar_config_valida_acepta_config_completa():
    assert avatar_config_valida(dict(AVATAR_POR_DEFECTO)) is True


def test_avatar_config_valida_acepta_config_parcial():
    assert avatar_config_valida({"pelo_color": "rubio"}) is True


def test_avatar_config_valida_rechaza_categoria_desconocida():
    assert avatar_config_valida({"sombrero": "de_copa"}) is False


def test_avatar_config_valida_rechaza_valor_invalido():
    assert avatar_config_valida({"piel": "morado"}) is False


def test_avatar_config_valida_rechaza_formato_legado():
    assert avatar_config_valida({"color": "#5C6BC0", "icono": "🐱"}) is False


def test_fusionar_avatar_config_aplica_default_y_cambios():
    fusionado = fusionar_avatar_config({}, {"pelo_color": "rubio"})
    assert fusionado["pelo_color"] == "rubio"
    assert fusionado["cara"] == AVATAR_POR_DEFECTO["cara"]  # el resto sale del default


def test_fusionar_avatar_config_ignora_base_legada():
    """Si la config guardada es el formato viejo, no se mezcla con el
    catálogo nuevo — se arranca de cero desde el default."""
    fusionado = fusionar_avatar_config({"color": "#5C6BC0", "icono": "🐱"}, {"pelo_color": "rubio"})
    assert "color" not in fusionado
    assert "icono" not in fusionado
    assert fusionado["pelo_color"] == "rubio"
    assert fusionado["cara"] == AVATAR_POR_DEFECTO["cara"]


# --- PATCH /perfil/avatar (HTTP) ---------------------------------------

def test_registro_nuevo_usa_avatar_por_defecto(client, app):
    token = _registrar(client)
    r = client.get("/perfil-actual", headers=_auth(token))
    assert r.get_json()["data"]["usuario"]["avatar"] == AVATAR_POR_DEFECTO


def test_patch_avatar_parcial_cambia_solo_esa_categoria(client):
    token = _registrar(client)

    r = client.patch("/perfil/avatar", json={"pelo_color": "rubio"}, headers=_auth(token))
    body = r.get_json()
    assert r.status_code == 200
    avatar = body["data"]["usuario"]["avatar"]
    assert avatar["pelo_color"] == "rubio"
    assert avatar["cara"] == AVATAR_POR_DEFECTO["cara"]  # no tocado, sigue el default


def test_patch_avatar_dos_cambios_seguidos_se_acumulan(client):
    token = _registrar(client)

    client.patch("/perfil/avatar", json={"pelo_color": "rubio"}, headers=_auth(token))
    r = client.patch("/perfil/avatar", json={"ropa_color": "rojo"}, headers=_auth(token))
    avatar = r.get_json()["data"]["usuario"]["avatar"]
    assert avatar["pelo_color"] == "rubio"  # el cambio anterior sigue ahí
    assert avatar["ropa_color"] == "rojo"


def test_patch_avatar_categoria_invalida_falla(client):
    token = _registrar(client)
    r = client.patch("/perfil/avatar", json={"sombrero": "de_copa"}, headers=_auth(token))
    assert r.status_code == 400
    assert r.get_json()["ok"] is False


def test_patch_avatar_valor_invalido_falla_y_no_guarda_nada(client):
    token = _registrar(client)
    r = client.patch("/perfil/avatar", json={"piel": "morado"}, headers=_auth(token))
    assert r.status_code == 400

    r_perfil = client.get("/perfil-actual", headers=_auth(token))
    assert r_perfil.get_json()["data"]["usuario"]["avatar"] == AVATAR_POR_DEFECTO


def test_patch_avatar_requiere_token(client):
    r = client.patch("/perfil/avatar", json={"pelo_color": "rubio"})
    assert r.status_code == 401


def test_patch_avatar_migra_formato_legado_a_uno_nuevo_completo(client, app):
    token = _registrar(client)

    with app.app_context():
        from extensions import db
        from core.modelo_eventos import Usuario

        usuario = Usuario.query.filter_by(email="ana@test.com").first()
        usuario.avatar_config_json = {"color": "#5C6BC0", "icono": "🐱"}
        db.session.commit()

    r = client.patch("/perfil/avatar", json={"pelo_color": "rubio"}, headers=_auth(token))
    avatar = r.get_json()["data"]["usuario"]["avatar"]
    assert "color" not in avatar
    assert "icono" not in avatar
    assert avatar["pelo_color"] == "rubio"
    assert set(avatar.keys()) == set(AVATAR_POR_DEFECTO.keys())
