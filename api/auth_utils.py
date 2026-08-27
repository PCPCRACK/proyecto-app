"""
api/auth_utils.py — identificar al usuario autenticado en la API JSON.

Reemplaza a `current_user` de Flask-Login dentro de api/: el usuario
se identifica por el JWT de la request (header
`Authorization: Bearer <token>`), no por la sesión de navegador.
dashboard/ (Jinja) sigue usando Flask-Login para su propia sesión —
ver extensions.py — son dos mecanismos de auth independientes.
"""
from flask_jwt_extended import get_jwt_identity

from extensions import db
from core.modelo_eventos import Usuario


def usuario_actual() -> Usuario | None:
    """Devuelve el Usuario del token JWT de la request actual. Solo
    tiene sentido llamarla dentro de una vista decorada con
    @jwt_required() (si no, no hay identidad que leer)."""
    usuario_id = get_jwt_identity()
    if usuario_id is None:
        return None
    return db.session.get(Usuario, int(usuario_id))
