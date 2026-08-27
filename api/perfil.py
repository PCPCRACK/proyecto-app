"""
api/perfil.py — perfil de usuario: avatar, comunidades a las que
pertenece y su "cuadro de trofeos" (historial de ResultadoTemporada de
temporadas ya cerradas, agrupado por comunidad). API JSON,
autenticación JWT — ver api/auth_utils.py.
"""
from flask import Blueprint
from flask_jwt_extended import jwt_required

from core.modelo_eventos import MembresiaComunidad, ResultadoTemporada, Temporada, Comunidad
from api.auth_utils import usuario_actual
from api.respuestas import ok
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
