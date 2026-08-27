"""
app.py — application factory.

Punto único donde se conectan extensiones (extensions.py), el modelo
(core/modelo_eventos.py) y las rutas (api/ + dashboard/). El resto del
código nunca importa Flask() directamente, siempre pasa por create_app().

También arranca (si HABILITAR_CRON_TEMPORADAS está activo y no estamos
en TESTING) el scheduler en proceso que cierra automáticamente las
temporadas vencidas — ver _iniciar_cron_temporadas más abajo.

Migración a API JSON (para consumir desde React Native): api/ pasó de
sesión (Flask-Login) a JWT (flask-jwt-extended) — ver
api/auth_utils.py. CORS abierto (flask-cors) para que la app móvil
pueda pegarle a la API en desarrollo; en producción hay que restringir
`origins` acá a los dominios reales. dashboard/ (Jinja) queda tal cual
estaba, sin borrar, pero sus formularios ya no funcionan de punta a
punta porque golpean estos mismos endpoints, que ahora devuelven JSON
en vez de redirigir — ver README, sección "API JSON / JWT".
"""
import os

from flask import Flask, jsonify
from flask_cors import CORS
from werkzeug.exceptions import HTTPException

from config import Config
from extensions import db, login_manager, jwt


def create_app(config_class=Config):
    # static_folder=None: el frontend vive en dashboard/ (su propio
    # blueprint, con su propio static_folder — ver dashboard/__init__.py),
    # no en una carpeta static/ en la raíz del proyecto (que no existe).
    # Flask registra por defecto una ruta /static/<filename> propia de la
    # app apuntando a esa carpeta inexistente; como coincide byte a byte
    # con la ruta que registra el blueprint (también /static/<filename>,
    # mismo static_url_path), esa ruta "fantasma" le ganaba el enrutamiento
    # a la del blueprint y el CSS real daba 404 aunque url_for generara
    # la URL "correcta". Desactivarla acá deja una sola ruta, la del
    # blueprint, sirviendo el CSS de verdad.
    app = Flask(__name__, static_folder=None)
    app.config.from_object(config_class)

    # Sin restringir orígenes por ahora (MVP / la app móvil todavía no
    # tiene un dominio fijo). Ajustar `origins=[...]` a los dominios
    # reales antes de ir a producción.
    CORS(app)

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(os.path.join(os.path.dirname(app.instance_path), "instance"), exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    jwt.init_app(app)

    # Los error handlers por defecto de flask-jwt-extended devuelven
    # JSON pero con otra forma ({"msg": "..."}); los normalizamos acá
    # al mismo {"ok": false, "error": "..."} que usa el resto de la API.
    @jwt.unauthorized_loader
    def _jwt_sin_token(_motivo):
        return jsonify({"ok": False, "error": "Falta el token de autenticación (header Authorization: Bearer <token>)."}), 401

    @jwt.invalid_token_loader
    def _jwt_invalido(_motivo):
        return jsonify({"ok": False, "error": "Token inválido."}), 422

    @jwt.expired_token_loader
    def _jwt_expirado(_jwt_header, _jwt_payload):
        return jsonify({"ok": False, "error": "El token expiró, iniciá sesión de nuevo."}), 401

    # El modelo canónico debe importarse antes de create_all() para que
    # SQLAlchemy conozca todas las tablas.
    from core import modelo_eventos  # noqa: F401

    from dashboard import dashboard_bp
    from api import register_blueprints

    app.register_blueprint(dashboard_bp)
    register_blueprints(app)

    with app.app_context():
        db.create_all()

    @app.template_filter("fecha")
    def formato_fecha(valor):
        if valor is None:
            return "-"
        return valor.strftime("%d/%m/%Y %H:%M")

    # --- Errores en JSON (API pura) -------------------------------------
    # Con esto las vistas de api/ pueden seguir usando abort(403),
    # get_or_404(), etc. tal cual sin envolver cada una en try/except:
    # cualquier HTTPException (400/401/403/404/405/422...) sale como
    # {"ok": false, "error": "..."} en vez de la página HTML por defecto
    # de Flask. El handler de 413 es más específico y gana por encima
    # de este genérico (Flask siempre prioriza el match más específico).
    @app.errorhandler(413)
    def archivo_muy_grande(_error):
        # Bug reportado ("subir evidencia no funciona"): sin este
        # handler, Werkzeug devuelve una página HTML cruda "413 Request
        # Entity Too Large" para cualquier foto de celular que supere
        # el límite — acá también en JSON, consistente con el resto.
        max_mb = app.config.get("MAX_CONTENT_LENGTH", 0) // (1024 * 1024)
        mensaje = f"La foto pesa demasiado (máximo {max_mb} MB). Comprimila o elegí una más liviana."
        return jsonify({"ok": False, "error": mensaje}), 413

    @app.errorhandler(HTTPException)
    def error_http_en_json(e: HTTPException):
        return jsonify({"ok": False, "error": e.description or e.name}), e.code

    if app.config.get("HABILITAR_CRON_TEMPORADAS") and not app.config.get("TESTING"):
        _iniciar_cron_temporadas(app)

    return app


def _iniciar_cron_temporadas(app: Flask) -> None:
    """Arranca un scheduler en proceso (APScheduler) que cierra
    automáticamente las temporadas vencidas, sin depender de que un
    admin apriete el botón manual ni de configurar un cron del sistema
    operativo. Reemplaza el cierre 100% manual del MVP original."""
    # En modo debug, el reloader de Werkzeug importa la app dos veces
    # (proceso padre + proceso hijo que sí sirve requests); si no
    # filtramos por WERKZEUG_RUN_MAIN terminamos con dos schedulers
    # corriendo el mismo job en paralelo.
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return

    from apscheduler.schedulers.background import BackgroundScheduler

    from core.temporadas import cerrar_temporadas_vencidas

    def job():
        with app.app_context():
            cerradas = cerrar_temporadas_vencidas()
            if cerradas:
                app.logger.info(f"Cron: {len(cerradas)} temporada(s) vencida(s) cerrada(s) automáticamente.")

    scheduler = BackgroundScheduler(daemon=True)
    intervalo_min = app.config.get("INTERVALO_CRON_TEMPORADAS_MIN", 60)
    scheduler.add_job(job, "interval", minutes=intervalo_min, id="cerrar_temporadas_vencidas")
    scheduler.start()
    app.extensions["scheduler_temporadas"] = scheduler
