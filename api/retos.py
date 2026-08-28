"""
api/retos.py — administración de TipoReto dentro de una comunidad.
Solo el admin de la comunidad puede crear tipos de reto.

El método de verificación ya no es fijo: "alto" ahora dispara
verificación automática por salud ("salud_automatica", ver
core/verificadores/) en vez de evidencia+votación ("votacion"). Se
elige solo a partir de nivel_confianza, no es un campo libre — así el
resto del sistema (api/envios.py, la app móvil) puede confiar en que
"alto" siempre significa lo mismo. API JSON, autenticación JWT — ver
api/auth_utils.py.
"""
from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from extensions import db
from core.modelo_eventos import Comunidad, MembresiaComunidad, TipoReto
from core.verificadores.base import METRICAS_CONOCIDAS
from api.auth_utils import usuario_actual
from api.respuestas import ok, error
from api.serializadores import serializar_tipo_reto

retos_bp = Blueprint("retos", __name__, url_prefix="/comunidades/<int:comunidad_id>/retos")

NIVELES_CONFIANZA = ("alto", "medio", "bajo")


def _admin_o_error(comunidad_id):
    """Devuelve (membresia, None) si el usuario actual es admin de la
    comunidad, o (None, respuesta_de_error) si no."""
    usuario = usuario_actual()
    membresia = MembresiaComunidad.query.filter_by(usuario_id=usuario.id, comunidad_id=comunidad_id).first()
    if membresia is None:
        return None, error("No pertenecés a esta comunidad.", 403)
    if not membresia.es_admin:
        return None, error("Solo un admin puede crear tipos de reto.", 403)
    return membresia, None


@retos_bp.route("/crear", methods=["POST"])
@jwt_required()
def crear(comunidad_id):
    comunidad = db.session.get(Comunidad, comunidad_id)
    if comunidad is None:
        return error("Comunidad no encontrada.", 404)

    _membresia, resp_error = _admin_o_error(comunidad_id)
    if resp_error is not None:
        return resp_error

    body = request.get_json(silent=True) or request.form
    nombre = (body.get("nombre") or "").strip()
    descripcion = (body.get("descripcion") or "").strip()
    nivel_confianza = body.get("nivel_confianza") or "medio"
    puntos_base_raw = str(body.get("puntos_base") or "").strip()

    errores = []
    if not nombre:
        errores.append("El nombre del reto es obligatorio.")
    if nivel_confianza not in NIVELES_CONFIANZA:
        errores.append("Nivel de confianza inválido.")
    try:
        puntos_base = int(puntos_base_raw)
        if puntos_base <= 0:
            errores.append("Los puntos base deben ser un número positivo.")
    except ValueError:
        errores.append("Los puntos base deben ser un número entero.")
        puntos_base = None

    # nivel_confianza="alto" -> verificación automática por salud: hace
    # falta saber qué métrica y qué umbral. Para "medio"/"bajo" estos
    # campos se ignoran aunque el cliente los mande (siguen siendo
    # evidencia + votación, sin métrica de por medio).
    metrica_requerida = None
    valor_objetivo = None
    if nivel_confianza == "alto":
        metrica_requerida = (body.get("metrica_requerida") or "").strip()
        valor_objetivo_raw = str(body.get("valor_objetivo") or "").strip()

        if metrica_requerida not in METRICAS_CONOCIDAS:
            errores.append(
                f"Elegí una métrica válida para verificación automática ({', '.join(METRICAS_CONOCIDAS)})."
            )
        try:
            valor_objetivo = float(valor_objetivo_raw)
            if valor_objetivo <= 0:
                errores.append("El valor objetivo debe ser un número positivo.")
        except ValueError:
            errores.append("El valor objetivo debe ser un número.")
            valor_objetivo = None

    if errores:
        return error(" ".join(errores), 400)

    tipo_reto = TipoReto(
        comunidad_id=comunidad_id,
        nombre=nombre,
        descripcion=descripcion,
        puntos_base=puntos_base,
        nivel_confianza=nivel_confianza,
        metodo_verificacion="salud_automatica" if nivel_confianza == "alto" else "votacion",
        metrica_requerida=metrica_requerida,
        valor_objetivo=valor_objetivo,
    )
    db.session.add(tipo_reto)
    db.session.commit()

    return ok({"tipo_reto": serializar_tipo_reto(tipo_reto)}, status=201)
