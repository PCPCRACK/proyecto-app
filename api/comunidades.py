"""
api/comunidades.py — crear comunidad, unirse (por código o por zona
geográfica), ver detalle (ranking + retos + cola de votación) y cerrar
temporada (acción de admin). API JSON, autenticación JWT — ver
api/auth_utils.py.

El cierre de temporada (calcular ranking final + archivar resultados)
corre en un hilo de background en vez de bloquear la request del
admin — ver cerrar_temporada() y _iniciar_cierre_en_background() más
abajo. No se usa una cola de tareas externa (RQ/Celery + Redis): para
el tamaño "grupos pequeños" del MVP, un hilo en el mismo proceso
alcanza y no agrega infraestructura que instalar/correr aparte.
"""
import threading

from flask import Blueprint, current_app, request
from flask_jwt_extended import jwt_required

from extensions import db
from core.modelo_eventos import Comunidad, MembresiaComunidad, Envio, Temporada
from core.motor_puntos import calcular_ranking_temporada
from core.temporadas import obtener_temporada_activa, cerrar_temporada as cerrar_temporada_core
from adaptadores import obtener_adaptador
from adaptadores.base import CredencialInvalidaError
from api.auth_utils import usuario_actual
from api.respuestas import ok, error
from api.serializadores import (
    serializar_comunidad,
    serializar_envio,
    serializar_fila_ranking,
    serializar_membresia,
    serializar_temporada,
    serializar_tipo_reto,
)

comunidades_bp = Blueprint("comunidades", __name__, url_prefix="/comunidades")


def _membresia(comunidad_id):
    """Devuelve la membresía del usuario actual en la comunidad, o
    None si no pertenece a ella. A diferencia de la versión anterior
    (que hacía abort(403) acá mismo), cada vista decide el mensaje de
    error para poder distinguir "comunidad no existe" de "no sos
    miembro" cuando hace falta."""
    usuario = usuario_actual()
    return MembresiaComunidad.query.filter_by(usuario_id=usuario.id, comunidad_id=comunidad_id).first()


@comunidades_bp.route("/", methods=["GET"])
@jwt_required()
def index():
    usuario = usuario_actual()
    membresias = (
        MembresiaComunidad.query.filter_by(usuario_id=usuario.id)
        .join(Comunidad)
        .order_by(Comunidad.fecha_creacion.desc())
        .all()
    )
    return ok({"comunidades": [serializar_membresia(m) for m in membresias]})


@comunidades_bp.route("/crear", methods=["POST"])
@jwt_required()
def crear():
    usuario = usuario_actual()
    body = request.get_json(silent=True) or request.form
    nombre = (body.get("nombre") or "").strip()
    tipo = body.get("tipo") or "grupo_codigo"
    codigo_postal = (body.get("codigo_postal") or "").strip()

    if not nombre:
        return error("El nombre de la comunidad es obligatorio.", 400)

    try:
        adaptador = obtener_adaptador(tipo)
    except ValueError:
        return error("Tipo de comunidad inválido.", 400)

    kwargs_credencial = {"codigo_postal": codigo_postal} if tipo == "zona_geografica" else {}

    try:
        comunidad = adaptador.crear_comunidad(nombre=nombre, creador=usuario, **kwargs_credencial)
    except ValueError as e:
        # p.ej. código postal con formato inválido o ya usado por otra
        # zona (ver adaptadores/zona_geografica.py).
        return error(str(e), 400)

    return ok({"comunidad": serializar_comunidad(comunidad)}, status=201)


@comunidades_bp.route("/unirse", methods=["POST"])
@jwt_required()
def unirse():
    usuario = usuario_actual()
    body = request.get_json(silent=True) or request.form
    tipo = body.get("tipo") or "grupo_codigo"
    codigo = (body.get("codigo") or "").strip().upper()
    codigo_postal = (body.get("codigo_postal") or "").strip()
    direccion = (body.get("direccion") or "").strip()

    if tipo == "zona_geografica":
        if not direccion:
            return error("Escribí tu dirección para poder verificar tu zona (no se muestra a nadie más).", 400)
        comunidad = Comunidad.query.filter_by(tipo="zona_geografica", codigo_invitacion=codigo_postal).first()
        credencial_aportada = codigo_postal
        datos_join = {"direccion": direccion}
        mensaje_no_encontrada = "No existe ninguna zona registrada con ese código postal."
    else:
        comunidad = Comunidad.query.filter_by(tipo="grupo_codigo", codigo_invitacion=codigo).first()
        credencial_aportada = codigo
        datos_join = {}
        mensaje_no_encontrada = "No existe ninguna comunidad con ese código."

    if comunidad is None:
        return error(mensaje_no_encontrada, 404)

    adaptador = obtener_adaptador(comunidad.tipo)
    try:
        adaptador.unirse(comunidad, usuario, credencial_aportada, **datos_join)
    except CredencialInvalidaError as e:
        return error(str(e), 400)

    return ok({"comunidad": serializar_comunidad(comunidad)})


@comunidades_bp.route("/<int:comunidad_id>", methods=["GET"])
@jwt_required()
def detalle(comunidad_id):
    usuario = usuario_actual()
    comunidad = db.session.get(Comunidad, comunidad_id)
    if comunidad is None:
        return error("Comunidad no encontrada.", 404)

    membresia = _membresia(comunidad_id)
    if membresia is None:
        return error("No pertenecés a esta comunidad.", 403)

    temporada = obtener_temporada_activa(comunidad_id)
    ranking = calcular_ranking_temporada(comunidad_id, temporada.fecha_inicio, temporada.fecha_fin)

    envios_pendientes = (
        Envio.query.join(Envio.tipo_reto)
        .filter_by(comunidad_id=comunidad_id)
        .filter(Envio.estado == "pendiente")
        .order_by(Envio.timestamp.desc())
        .all()
    )

    temporadas_cerradas = (
        Temporada.query.filter_by(comunidad_id=comunidad_id, estado="cerrada")
        .order_by(Temporada.fecha_fin.desc())
        .all()
    )

    return ok({
        "comunidad": serializar_comunidad(comunidad),
        "membresia": serializar_membresia(membresia, incluir_comunidad=False),
        "temporada": serializar_temporada(temporada),
        "ranking": [serializar_fila_ranking(f) for f in ranking],
        "tipos_reto": [serializar_tipo_reto(r) for r in comunidad.tipos_reto],
        "envios_pendientes": [serializar_envio(e, usuario_actual_id=usuario.id) for e in envios_pendientes],
        "temporadas_cerradas": [serializar_temporada(t) for t in temporadas_cerradas],
    })


def _iniciar_cierre_en_background(app, temporada_id: int) -> threading.Thread:
    """Corre cerrar_temporada_core() en un hilo aparte, con su propio
    app_context (el de la request original ya no existe cuando el
    hilo se ejecuta). Devuelve el Thread ya iniciado — quien llame
    normalmente lo ignora (fire-and-forget), pero exponerlo permite
    a los tests hacer .join() y esperar el cierre de forma determinista."""

    def _trabajo():
        with app.app_context():
            try:
                cerrar_temporada_core(temporada_id)
            except Exception:
                app.logger.exception(f"Error cerrando temporada {temporada_id} en background")

    hilo = threading.Thread(target=_trabajo, daemon=True)
    hilo.start()
    return hilo


@comunidades_bp.route("/<int:comunidad_id>/cerrar_temporada", methods=["POST"])
@jwt_required()
def cerrar_temporada(comunidad_id):
    membresia = _membresia(comunidad_id)
    if membresia is None:
        return error("No pertenecés a esta comunidad.", 403)
    if not membresia.es_admin:
        return error("Solo un admin puede cerrar la temporada.", 403)

    temporada = obtener_temporada_activa(comunidad_id)
    if temporada.estado == "cerrando":
        return ok({
            "mensaje": "La temporada ya se está cerrando en segundo plano.",
            "temporada": serializar_temporada(temporada),
        })

    if current_app.config.get("TESTING"):
        # En tests corre síncrono: no hay forma de esperar un hilo de
        # background desde el test client.
        cerrar_temporada_core(temporada.id)
        nueva = obtener_temporada_activa(comunidad_id)
        return ok({
            "mensaje": "Temporada cerrada. El ranking quedó archivado y empieza una temporada nueva.",
            "temporada": serializar_temporada(nueva),
        })

    temporada.estado = "cerrando"
    db.session.commit()
    _iniciar_cierre_en_background(current_app._get_current_object(), temporada.id)
    return ok({
        "mensaje": "Cerrando temporada en segundo plano: el ranking se está archivando.",
        "temporada": serializar_temporada(temporada),
    })
