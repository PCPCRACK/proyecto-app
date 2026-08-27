"""
core/emails.py
================
Verificación de email y recuperación de contraseña: generación/validación
de tokens firmados y "envío" de correos.

No hay proveedor SMTP configurado en este MVP (decisión tomada con el
usuario): enviar_email() imprime el correo en la consola del servidor
en vez de mandarlo de verdad. Punto de extensión para envío real: si
MAIL_SERVER está configurado (variables de entorno), reemplazar el
cuerpo de esta función por un envío vía smtplib; el resto del código
(rutas, tokens) no necesita cambiar.

Los tokens se firman con itsdangerous usando la SECRET_KEY de la app
(ya es una dependencia de Flask, no hace falta agregar nada nuevo). El
"salt" distingue el propósito del token para que uno de verificación
de email no sirva como reset de contraseña ni viceversa.
"""
from flask import current_app
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer

SALT_VERIFICACION_EMAIL = "verificar-email"
SALT_RESET_PASSWORD = "reset-password"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def generar_token(email: str, salt: str) -> str:
    return _serializer().dumps(email, salt=salt)


def leer_token(token: str, salt: str, max_age_segundos: int) -> str | None:
    """Devuelve el email codificado en el token si es válido y no expiró,
    o None si es inválido/expiró/fue manipulado."""
    try:
        return _serializer().loads(token, salt=salt, max_age=max_age_segundos)
    except (BadSignature, SignatureExpired):
        return None


def enviar_email(destinatario: str, asunto: str, cuerpo: str) -> None:
    current_app.logger.info(
        "\n--- EMAIL (modo dev, no se envía de verdad; configura MAIL_SERVER para envío real) ---\n"
        f"Para: {destinatario}\nAsunto: {asunto}\n\n{cuerpo}\n"
        "--- fin email ---\n"
    )
