"""
api/respuestas.py — formato JSON consistente para toda la API:

    { "ok": true,  "data": {...} }         en éxito
    { "ok": false, "error": "mensaje" }    en error

Todas las vistas de api/ (auth, comunidades, retos, envios, perfil)
devuelven las respuestas de éxito a través de ok(); los errores de
negocio (validaciones, credenciales inválidas, etc.) a través de
error(). Los errores HTTP genéricos (403 de @jwt_required, 404 de
get_or_404, etc.) los normaliza un error handler en app.py al mismo
formato, así que las vistas no necesitan un try/except para eso.
"""
from flask import jsonify


def ok(data=None, status: int = 200):
    payload = {"ok": True}
    if data is not None:
        payload["data"] = data
    return jsonify(payload), status


def error(mensaje: str, status: int = 400):
    return jsonify({"ok": False, "error": mensaje}), status
