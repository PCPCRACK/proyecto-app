"""
api/foro.py — foro simple por comunidad: listar publicaciones
(paginado), crear (texto + foto opcional, reusa la misma lógica de
guardado de archivos que api/envios.py) y borrar (dueño de la
publicación, o admin de la comunidad). API JSON, autenticación JWT —
ver api/auth_utils.py.

Moderación: para este MVP alcanza con "borrar la propia" / "un admin
borra cualquiera" — no hay reportes, baneos ni edición. Es el mismo
nivel de moderación "básico" que ya se decidió para el resto del MVP.
"""
import os
import uuid

from flask import Blueprint, current_app, request, url_for
from flask_jwt_extended import jwt_required
from werkzeug.utils import secure_filename

from extensions import db
from core.modelo_eventos import Comunidad, MembresiaComunidad, PublicacionForo
from api.auth_utils import usuario_actual
from api.respuestas import ok, error
from api.serializadores import serializar_publicacion_foro

foro_bp = Blueprint("foro", __name__)


def _membresia(comunidad_id):
    usuario = usuario_actual()
    return MembresiaComunidad.query.filter_by(usuario_id=usuario.id, comunidad_id=comunidad_id).first()


def _extension_permitida(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in current_app.config["EXTENSIONES_PERMITIDAS"]
    )


def _cuerpo():
    """JSON o form-encoded/multipart — la app móvil manda esto último
    cuando hay foto adjunta, igual que en api/envios.py."""
    return request.get_json(silent=True) or request.form


@foro_bp.route("/comunidades/<int:comunidad_id>/foro", methods=["GET"])
@jwt_required()
def listar(comunidad_id):
    usuario = usuario_actual()
    comunidad = db.session.get(Comunidad, comunidad_id)
    if comunidad is None:
        return error("Comunidad no encontrada.", 404)

    membresia = _membresia(comunidad_id)
    if membresia is None:
        return error("No pertenecés a esta comunidad.", 403)

    try:
        pagina = int(request.args.get("pagina", 1))
    except ValueError:
        pagina = 1
    pagina = max(pagina, 1)
    por_pagina = current_app.config.get("PUBLICACIONES_FORO_POR_PAGINA", 20)

    paginado = (
        PublicacionForo.query.filter_by(comunidad_id=comunidad_id)
        .order_by(PublicacionForo.timestamp.desc())
        .paginate(page=pagina, per_page=por_pagina, error_out=False)
    )

    return ok({
        "publicaciones": [
            serializar_publicacion_foro(p, usuario_actual_id=usuario.id, es_admin=membresia.es_admin)
            for p in paginado.items
        ],
        "pagina": pagina,
        "por_pagina": por_pagina,
        "total": paginado.total,
        "total_paginas": paginado.pages,
    })


@foro_bp.route("/comunidades/<int:comunidad_id>/foro", methods=["POST"])
@jwt_required()
def crear(comunidad_id):
    usuario = usuario_actual()
    comunidad = db.session.get(Comunidad, comunidad_id)
    if comunidad is None:
        return error("Comunidad no encontrada.", 404)

    membresia = _membresia(comunidad_id)
    if membresia is None:
        return error("No pertenecés a esta comunidad.", 403)

    texto = (_cuerpo().get("texto") or "").strip()

    foto_url = None
    ruta_absoluta = None
    archivo = request.files.get("foto")
    if archivo is not None and archivo.filename:
        if not _extension_permitida(archivo.filename):
            return error("Formato de imagen no soportado (usa png, jpg, jpeg, gif o webp).", 400)
        nombre_seguro = secure_filename(archivo.filename)
        nombre_unico = f"{uuid.uuid4().hex}_{nombre_seguro}"
        ruta_absoluta = os.path.join(current_app.config["UPLOAD_FOLDER"], nombre_unico)
        archivo.save(ruta_absoluta)
        foto_url = url_for("dashboard.uploads", filename=nombre_unico)

    if not texto and not foto_url:
        if ruta_absoluta and os.path.exists(ruta_absoluta):
            os.remove(ruta_absoluta)
        return error("La publicación necesita texto o una foto.", 400)

    publicacion = PublicacionForo(
        comunidad_id=comunidad_id, usuario_id=usuario.id, texto=texto, foto_url=foto_url,
    )
    db.session.add(publicacion)
    db.session.commit()

    return ok(
        {"publicacion": serializar_publicacion_foro(publicacion, usuario_actual_id=usuario.id, es_admin=membresia.es_admin)},
        status=201,
    )


@foro_bp.route("/foro/<int:publicacion_id>", methods=["DELETE"])
@jwt_required()
def eliminar(publicacion_id):
    usuario = usuario_actual()
    publicacion = db.session.get(PublicacionForo, publicacion_id)
    if publicacion is None:
        return error("Publicación no encontrada.", 404)

    membresia = _membresia(publicacion.comunidad_id)
    if membresia is None:
        return error("No pertenecés a esta comunidad.", 403)

    if publicacion.usuario_id != usuario.id and not membresia.es_admin:
        return error("Solo podés borrar tus propias publicaciones (o ser admin de la comunidad).", 403)

    # Igual que con las fotos de evidencia rechazadas: no dejar el
    # archivo huérfano en uploads/ si tenía una.
    if publicacion.foto_url:
        nombre_archivo = publicacion.foto_url.rsplit("/", 1)[-1]
        ruta_absoluta = os.path.join(current_app.config["UPLOAD_FOLDER"], nombre_archivo)
        if os.path.exists(ruta_absoluta):
            os.remove(ruta_absoluta)

    db.session.delete(publicacion)
    db.session.commit()
    return ok({"mensaje": "Publicación eliminada."})
