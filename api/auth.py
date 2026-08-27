"""
api/auth.py — registro, login, logout, verificación de email y
recuperación de contraseña. API JSON, autenticación por JWT
(flask-jwt-extended) en vez de sesión — ver api/auth_utils.py y el
README ("API JSON / JWT").

El modelo mínimo pedido para Usuario no incluía credenciales; se
agregaron email + password_hash (ver core/modelo_eventos.py). El
avatar es por capas (ver core/avatar.py); un usuario nuevo arranca con
AVATAR_POR_DEFECTO y lo personaliza después con
PATCH /perfil/avatar. Cuentas viejas (de antes del sistema de capas)
pueden seguir teniendo el formato legado {"color","icono"} en
avatar_config_json — nadie las migra a la fuerza, se resuelve solo la
primera vez que el usuario guarda un cambio de avatar (ver
core/avatar.fusionar_avatar_config).

Nota sobre dashboard/: sigue con su propio login por sesión
(Flask-Login, extensions.login_manager) para que `current_user` no
rompa sus plantillas, pero como estos mismos endpoints ahora devuelven
JSON en vez de redirigir con una sesión, el login por navegador dejó
de funcionar de punta a punta — es la consecuencia esperada de
convertir la API (decisión tomada con el usuario: dashboard/ se deja
sin borrar, no se pidió que siguiera funcionando).
"""
from flask import Blueprint, current_app, request
from flask_jwt_extended import create_access_token, jwt_required

from extensions import db, login_manager
from core.modelo_eventos import Usuario
from core.avatar import AVATAR_POR_DEFECTO
from core.emails import (
    SALT_RESET_PASSWORD,
    SALT_VERIFICACION_EMAIL,
    enviar_email,
    generar_token,
    leer_token,
)
from api.respuestas import ok, error
from api.auth_utils import usuario_actual
from api.serializadores import serializar_usuario_propio

auth_bp = Blueprint("auth", __name__)


# Sigue haciendo falta para que Flask-Login pueda resolver
# current_user en las plantillas de dashboard/ — nada de api/ lo usa.
@login_manager.user_loader
def cargar_usuario(usuario_id):
    return db.session.get(Usuario, int(usuario_id))


def _cuerpo() -> dict:
    """Acepta tanto JSON (`Content-Type: application/json`, lo normal
    desde React Native) como form-encoded, para no romper de más."""
    return request.get_json(silent=True) or request.form


def _enviar_email_verificacion(usuario: Usuario) -> None:
    token = generar_token(usuario.email, salt=SALT_VERIFICACION_EMAIL)
    # Ya no hay una vista HTML para armar el link con url_for; se arma
    # directo con el host de la API. Qué hacer con el token (deep link,
    # pantalla propia, etc.) queda del lado de la app móvil.
    link = f"{request.host_url.rstrip('/')}/verificar-email/{token}"
    enviar_email(
        usuario.email,
        "Verifica tu email en RetosApp",
        f"Hola {usuario.nombre},\n\nConfirma tu cuenta entrando a este link:\n{link}\n\n"
        "Si no creaste esta cuenta, ignora este mensaje.",
    )


@auth_bp.route("/registro", methods=["POST"])
def registro():
    body = _cuerpo()
    nombre = (body.get("nombre") or "").strip()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""

    errores = []
    if not nombre:
        errores.append("El nombre es obligatorio.")
    if not email:
        errores.append("El email es obligatorio.")
    if len(password) < 6:
        errores.append("La contraseña debe tener al menos 6 caracteres.")
    if email and Usuario.query.filter_by(email=email).first():
        errores.append("Ya existe una cuenta con ese email.")

    if errores:
        return error(" ".join(errores), 400)

    usuario = Usuario(nombre=nombre, email=email, avatar_config_json=dict(AVATAR_POR_DEFECTO))
    usuario.set_password(password)
    db.session.add(usuario)
    db.session.commit()

    _enviar_email_verificacion(usuario)

    access_token = create_access_token(identity=str(usuario.id))
    return ok({"access_token": access_token, "usuario": serializar_usuario_propio(usuario)}, status=201)


@auth_bp.route("/login", methods=["POST"])
def login():
    body = _cuerpo()
    email = (body.get("email") or "").strip().lower()
    password = body.get("password") or ""
    usuario = Usuario.query.filter_by(email=email).first()

    if usuario is None or not usuario.check_password(password):
        return error("Email o contraseña incorrectos.", 401)

    access_token = create_access_token(identity=str(usuario.id))
    return ok({"access_token": access_token, "usuario": serializar_usuario_propio(usuario)})


@auth_bp.route("/logout", methods=["POST"])
@jwt_required()
def logout():
    # JWT es stateless: no hay sesión del lado del servidor que cerrar.
    # "Cerrar sesión" en la app móvil es borrar el token guardado en el
    # dispositivo. No hay blacklist de tokens en este MVP — si hace
    # falta invalidar antes de que expire (ej. "cerrar sesión en todos
    # los dispositivos"), ese es el paso natural a futuro.
    return ok({"mensaje": "Sesión cerrada. Eliminá el token guardado en el dispositivo."})


@auth_bp.route("/verificar-email/<token>", methods=["GET"])
def verificar_email(token):
    horas = current_app.config.get("TOKEN_EXPIRACION_VERIFICACION_HORAS", 24)
    email = leer_token(token, salt=SALT_VERIFICACION_EMAIL, max_age_segundos=horas * 3600)
    if email is None:
        return error("El link de verificación no es válido o ya expiró.", 400)

    usuario = Usuario.query.filter_by(email=email).first()
    if usuario is None:
        return error("El link de verificación no es válido.", 400)

    usuario.email_verificado = True
    db.session.commit()
    return ok({"mensaje": "Email verificado correctamente.", "usuario": serializar_usuario_propio(usuario)})


@auth_bp.route("/reenviar-verificacion", methods=["POST"])
@jwt_required()
def reenviar_verificacion():
    usuario = usuario_actual()
    if usuario is None:
        return error("Usuario no encontrado.", 404)
    if usuario.email_verificado:
        return ok({"mensaje": "Tu email ya está verificado."})
    _enviar_email_verificacion(usuario)
    return ok({"mensaje": "Te reenviamos el email de verificación."})


@auth_bp.route("/olvidaste-password", methods=["POST"])
def olvidaste_password():
    body = _cuerpo()
    email = (body.get("email") or "").strip().lower()
    usuario = Usuario.query.filter_by(email=email).first()

    if usuario is not None:
        horas = current_app.config.get("TOKEN_EXPIRACION_RESET_HORAS", 1)
        token = generar_token(usuario.email, salt=SALT_RESET_PASSWORD)
        link = f"{request.host_url.rstrip('/')}/resetear-password/{token}"
        enviar_email(
            usuario.email,
            "Recupera tu contraseña en RetosApp",
            f"Hola {usuario.nombre},\n\nPara elegir una contraseña nueva entra a este link "
            f"(válido por {horas}h):\n{link}\n\nSi no pediste esto, ignora este mensaje.",
        )

    # Mensaje genérico siempre, exista o no el email — no revela qué
    # correos están registrados.
    return ok({"mensaje": "Si ese email está registrado, te enviamos instrucciones para recuperar tu contraseña."})


@auth_bp.route("/resetear-password/<token>", methods=["POST"])
def resetear_password(token):
    horas = current_app.config.get("TOKEN_EXPIRACION_RESET_HORAS", 1)
    email = leer_token(token, salt=SALT_RESET_PASSWORD, max_age_segundos=horas * 3600)
    if email is None:
        return error("El link de recuperación no es válido o ya expiró.", 400)

    password = _cuerpo().get("password") or ""
    if len(password) < 6:
        return error("La contraseña debe tener al menos 6 caracteres.", 400)

    usuario = Usuario.query.filter_by(email=email).first()
    if usuario is None:
        return error("El link de recuperación no es válido.", 400)

    usuario.set_password(password)
    db.session.commit()
    return ok({"mensaje": "Contraseña actualizada. Ya podés iniciar sesión."})


@auth_bp.route("/perfil-actual", methods=["GET"])
@jwt_required()
def perfil_actual():
    """Endpoint chico para que la app móvil valide el token guardado y
    recupere los datos básicos del usuario logueado (ej. al abrir la
    app). El perfil completo con historial vive en api/perfil.py."""
    usuario = usuario_actual()
    if usuario is None:
        return error("Usuario no encontrado.", 404)
    return ok({"usuario": serializar_usuario_propio(usuario)})
