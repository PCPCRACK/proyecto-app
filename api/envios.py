"""
api/envios.py — subir evidencia (foto) para un reto, votar envíos
pendientes, y verificar retos de nivel "alto" automáticamente con
datos de salud (ej. Health Connect en Android). Toda la lógica de
reglas de negocio (límite 24h, mínimo de votos, no votar el propio
envío, umbral de la métrica, etc.) vive en core/motor_puntos.py y
core/verificadores/; este módulo solo hace de capa HTTP (parsear el
request, manejar el archivo subido, devolver JSON). API JSON,
autenticación JWT — ver api/auth_utils.py.

Sigue aceptando multipart/form-data para la foto (React Native manda
el archivo igual que un navegador); lo que cambia es que la respuesta
es JSON con la URL guardada, no un redirect a una página.
"""
import os
import uuid

from flask import Blueprint, request, url_for, current_app
from flask_jwt_extended import jwt_required
from werkzeug.utils import secure_filename

from core.modelo_eventos import MembresiaComunidad, TipoReto, Envio
from core.motor_puntos import crear_envio, crear_envio_verificado, registrar_voto, ReglaNegocioError
from core.verificadores import obtener_verificador
from core.verificadores.base import VerificacionSaludError
from api.auth_utils import usuario_actual
from api.respuestas import ok, error
from api.serializadores import serializar_envio

envios_bp = Blueprint("envios", __name__)


def _es_miembro(comunidad_id) -> bool:
    usuario = usuario_actual()
    return MembresiaComunidad.query.filter_by(usuario_id=usuario.id, comunidad_id=comunidad_id).first() is not None


def _extension_permitida(filename: str) -> bool:
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in current_app.config["EXTENSIONES_PERMITIDAS"]
    )


@envios_bp.route("/comunidades/<int:comunidad_id>/retos/<int:tipo_reto_id>/envios", methods=["POST"])
@jwt_required()
def subir(comunidad_id, tipo_reto_id):
    if not _es_miembro(comunidad_id):
        return error("No pertenecés a esta comunidad.", 403)

    tipo_reto = TipoReto.query.filter_by(id=tipo_reto_id, comunidad_id=comunidad_id).first()
    if tipo_reto is None:
        return error("Tipo de reto no encontrado.", 404)

    archivo = request.files.get("foto")
    if archivo is None or archivo.filename == "":
        return error("Debés adjuntar una foto como evidencia.", 400)

    if not _extension_permitida(archivo.filename):
        return error("Formato de imagen no soportado (usa png, jpg, jpeg, gif o webp).", 400)

    nombre_seguro = secure_filename(archivo.filename)
    nombre_unico = f"{uuid.uuid4().hex}_{nombre_seguro}"
    ruta_absoluta = os.path.join(current_app.config["UPLOAD_FOLDER"], nombre_unico)
    archivo.save(ruta_absoluta)
    foto_url = url_for("dashboard.uploads", filename=nombre_unico)

    usuario = usuario_actual()
    try:
        envio = crear_envio(usuario, tipo_reto, foto_url)
    except ReglaNegocioError as e:
        os.remove(ruta_absoluta)  # no dejar el archivo huérfano si la regla lo rechaza
        return error(str(e), 400)

    return ok({"envio": serializar_envio(envio, usuario_actual_id=usuario.id)}, status=201)


@envios_bp.route("/comunidades/<int:comunidad_id>/retos/<int:tipo_reto_id>/verificar_salud", methods=["POST"])
@jwt_required()
def verificar_salud(comunidad_id, tipo_reto_id):
    if not _es_miembro(comunidad_id):
        return error("No pertenecés a esta comunidad.", 403)

    tipo_reto = TipoReto.query.filter_by(id=tipo_reto_id, comunidad_id=comunidad_id).first()
    if tipo_reto is None:
        return error("Tipo de reto no encontrado.", 404)

    if tipo_reto.metodo_verificacion != "salud_automatica":
        return error("Este reto no tiene verificación automática por salud habilitada.", 400)

    body = request.get_json(silent=True) or request.form
    metrica = (body.get("metrica") or "").strip()
    # "health_connect" es la única fuente integrada hoy (solo Android;
    # no se implementó Apple HealthKit ni Strava todavía) — se acepta
    # como parámetro para no tener que tocar este endpoint el día que
    # se sume otra, no porque el cliente pueda inventar cualquier valor
    # acá: obtener_verificador() rechaza cualquier fuente no registrada.
    fuente = (body.get("fuente") or "health_connect").strip()
    try:
        valor = float(body.get("valor"))
    except (TypeError, ValueError):
        return error("El valor reportado debe ser un número.", 400)

    try:
        verificador = obtener_verificador(fuente)
    except ValueError as e:
        return error(str(e), 400)

    usuario = usuario_actual()
    try:
        envio = crear_envio_verificado(usuario, tipo_reto, verificador, metrica, valor)
    except (ReglaNegocioError, VerificacionSaludError) as e:
        return error(str(e), 400)

    return ok({"envio": serializar_envio(envio, usuario_actual_id=usuario.id)}, status=201)


@envios_bp.route("/envios/<int:envio_id>/votar", methods=["POST"])
@jwt_required()
def votar(envio_id):
    envio = Envio.query.get(envio_id)
    if envio is None:
        return error("Envío no encontrado.", 404)

    comunidad_id = envio.tipo_reto.comunidad_id
    if not _es_miembro(comunidad_id):
        return error("No pertenecés a esta comunidad.", 403)

    body = request.get_json(silent=True) or request.form
    aprueba = str(body.get("aprueba", "")).lower() in ("si", "sí", "true", "1")

    usuario = usuario_actual()
    try:
        registrar_voto(usuario, envio, aprueba)
    except ReglaNegocioError as e:
        return error(str(e), 400)

    return ok({"envio": serializar_envio(envio, usuario_actual_id=usuario.id)})
