import os
from datetime import timedelta

BASE_DIR = os.path.abspath(os.path.dirname(__file__))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-cambiar-en-produccion")

    # Autenticación de la API (api/) por JWT — ver api/auth_utils.py.
    # dashboard/ (Jinja) sigue usando sesión de Flask-Login por
    # separado; los dos mecanismos conviven mientras dura la migración
    # a app móvil (ver README, sección "API JSON / JWT").
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", SECRET_KEY)
    # Sin refresh token en este MVP (no se pidió): el access token dura
    # bastante para no forzar reinicios de sesión seguidos en la app
    # móvil. Si más adelante hace falta invalidar tokens antes de que
    # expiren (ej. "cerrar sesión en todos los dispositivos"), el paso
    # natural es agregar una blacklist de tokens revocados.
    JWT_ACCESS_TOKEN_EXPIRES = timedelta(days=30)
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{os.path.join(BASE_DIR, 'instance', 'retos.db')}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
    MAX_CONTENT_LENGTH = 8 * 1024 * 1024  # 8 MB por request (limita el tamaño de fotos)
    EXTENSIONES_PERMITIDAS = {"png", "jpg", "jpeg", "gif", "webp"}

    # Reglas de negocio del MVP (centralizadas para poder ajustarlas fácil)
    VOTOS_POSITIVOS_REQUERIDOS = 3
    LIMITE_ENVIO_HORAS = 24
    DURACION_TEMPORADA_DIAS = 30
    PUBLICACIONES_FORO_POR_PAGINA = 20

    # Verificación de email / recuperación de contraseña (core/emails.py).
    # No hay proveedor SMTP configurado: por defecto los "emails" se
    # imprimen en la consola del servidor (modo dev). Para envío real,
    # implementar el envío en core/emails.enviar_email() usando estas
    # variables de entorno.
    MAIL_SERVER = os.environ.get("MAIL_SERVER")
    MAIL_REMITENTE = os.environ.get("MAIL_REMITENTE", "no-responder@retosapp.local")
    TOKEN_EXPIRACION_VERIFICACION_HORAS = 24
    TOKEN_EXPIRACION_RESET_HORAS = 1

    # Cron de cierre automático de temporadas vencidas (core/temporadas.py,
    # arrancado en app.py con APScheduler).
    HABILITAR_CRON_TEMPORADAS = True
    INTERVALO_CRON_TEMPORADAS_MIN = 60
