"""
api/perfil.py — perfil de usuario: avatar, comunidades a las que
pertenece y su "cuadro de trofeos" (historial de ResultadoTemporada de
temporadas ya cerradas, agrupado por comunidad). API JSON,
autenticación JWT — ver api/auth_utils.py.
"""
from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from extensions import db
from core.modelo_eventos import MembresiaComunidad, ResultadoTemporada, Temporada, Comunidad
from core.avatar import avatar_config_valida, fusionar_avatar_config
from api.auth_utils import usuario_actual
from api.respuestas import ok, error
from api.serializadores import serializar_membresia, serializar_resultado_temporada, serializar_usuario_propio

perfil_bp = Blueprint("perfil", __name__, url_prefix="/perfil")


@perfil_bp.route("/", methods=["GET"])
@jwt_required()
def ver():
    usuario = usuario_actual()

    membresias = (
        MembresiaComunidad.query.filter_by(usuario_id=usuario.id)
        .join(Comunidad)
        .order_by(Comunidad.nombre)
        .all()
    )

    historial = (
        ResultadoTemporada.query.filter_by(usuario_id=usuario.id)
        .join(Temporada, ResultadoTemporada.temporada_id == Temporada.id)
        .join(Comunidad, Temporada.comunidad_id == Comunidad.id)
        .order_by(Temporada.fecha_fin.desc())
        .add_columns(Comunidad.nombre.label("comunidad_nombre"))
        .all()
    )

    return ok({
        "usuario": serializar_usuario_propio(usuario),
        "comunidades": [serializar_membresia(m) for m in membresias],
        "historial": [
            serializar_resultado_temporada(resultado, comunidad_nombre=comunidad_nombre)
            for resultado, comunidad_nombre in historial
        ],
    })


@perfil_bp.route("/avatar", methods=["PATCH"])
@jwt_required()
def actualizar_avatar():
    """Actualiza el avatar por capas del usuario actual. Acepta una
    config parcial (ej. {"pelo_color": "rubio"}, solo la categoría que
    cambió) o completa — se fusiona con lo que ya había guardado (ver
    core/avatar.fusionar_avatar_config). El resultado de cualquier
    PATCH exitoso queda siempre en formato nuevo y completo, aunque el
    usuario todavía tuviera el placeholder viejo de color+ícono."""
    usuario = usuario_actual()
    cambios = request.get_json(silent=True) or {}
    if not isinstance(cambios, dict):
        return error("El body debe ser un objeto con las categorías a cambiar.", 400)

    nuevo_config = fusionar_avatar_config(usuario.avatar_config_json or {}, cambios)
    if not avatar_config_valida(nuevo_config):
        return error("Configuración de avatar inválida: revisá las categorías y opciones.", 400)

    usuario.avatar_config_json = nuevo_config
    db.session.commit()
    return ok({"usuario": serializar_usuario_propio(usuario)})
