"""
core/motor_puntos.py
=====================
Toda la lógica de puntaje, votación y ranking vive aquí. Nada en api/
debería sumar puntos o decidir si un envío pasa a "aprobado" por su
cuenta: siempre pasa por estas funciones, para tener un solo lugar
donde se aplican las reglas de negocio del MVP.
"""
from datetime import datetime, timedelta, timezone

from flask import current_app
from sqlalchemy import func

from extensions import db
from core.modelo_eventos import (
    Envio,
    TipoReto,
    Usuario,
    Voto,
    MembresiaComunidad,
    ahora_utc,
)


class ReglaNegocioError(Exception):
    """Se lanza cuando una acción viola una regla de negocio del MVP
    (límite anti-abuso, voto duplicado, votar el propio envío, etc.)."""


# ---------------------------------------------------------------------------
# Envíos
# ---------------------------------------------------------------------------
def usuario_puede_enviar(usuario_id: int, tipo_reto_id: int) -> tuple[bool, str | None]:
    """Regla anti-abuso: máx. 1 envío por usuario y tipo_reto cada 24h."""
    limite_horas = current_app.config.get("LIMITE_ENVIO_HORAS", 24)
    limite = ahora_utc() - timedelta(hours=limite_horas)

    ultimo = (
        Envio.query.filter_by(usuario_id=usuario_id, tipo_reto_id=tipo_reto_id)
        .filter(Envio.timestamp >= limite)
        .order_by(Envio.timestamp.desc())
        .first()
    )
    if ultimo is not None:
        return False, (
            f"Ya enviaste evidencia para este reto en las últimas {limite_horas}h "
            f"(último envío: {ultimo.timestamp.isoformat()})."
        )
    return True, None


def crear_envio(usuario: Usuario, tipo_reto: TipoReto, foto_url: str) -> Envio:
    puede, motivo = usuario_puede_enviar(usuario.id, tipo_reto.id)
    if not puede:
        raise ReglaNegocioError(motivo)

    envio = Envio(
        usuario_id=usuario.id,
        tipo_reto_id=tipo_reto.id,
        foto_url=foto_url,
        timestamp=ahora_utc(),
        estado="pendiente",
    )
    db.session.add(envio)
    db.session.commit()
    return envio


def crear_envio_verificado(usuario: Usuario, tipo_reto: TipoReto, verificador, metrica: str, valor: float) -> Envio:
    """Crea un Envio ya "aprobado" a partir de un dato de salud (retos
    con nivel_confianza="alto", metodo_verificacion="salud_automatica")
    — sin foto, sin pasar por votación. `verificador` es una instancia
    de core.verificadores.base.VerificadorSaludBase (ver
    core/verificadores/__init__.obtener_verificador).

    Reusa la MISMA regla anti-abuso de 24h que evidencia+foto
    (usuario_puede_enviar): es la misma tabla Envio la que cuenta,
    solo cambia cómo se aprueba. VerificacionSaludError (si el dato no
    alcanza) se deja propagar tal cual — la capa HTTP la atrapa igual
    que ReglaNegocioError (ver api/envios.py)."""
    puede, motivo = usuario_puede_enviar(usuario.id, tipo_reto.id)
    if not puede:
        raise ReglaNegocioError(motivo)

    verificador.verificar(tipo_reto, metrica, valor)  # levanta VerificacionSaludError si no alcanza

    envio = Envio(
        usuario_id=usuario.id,
        tipo_reto_id=tipo_reto.id,
        foto_url=None,
        timestamp=ahora_utc(),
        estado="aprobado",
        fuente_verificacion=verificador.fuente,
        metrica_reportada=metrica,
        valor_reportado=valor,
    )
    db.session.add(envio)
    db.session.commit()
    return envio


# ---------------------------------------------------------------------------
# Votación
# ---------------------------------------------------------------------------
def usuario_puede_votar(usuario_id: int, envio: Envio) -> tuple[bool, str | None]:
    if envio.usuario_id == usuario_id:
        return False, "No puedes votar tu propio envío."

    if envio.estado != "pendiente":
        return False, f"Este envío ya está en estado '{envio.estado}', no admite más votos."

    comunidad_id = envio.tipo_reto.comunidad_id
    es_miembro = (
        MembresiaComunidad.query.filter_by(usuario_id=usuario_id, comunidad_id=comunidad_id).first()
        is not None
    )
    if not es_miembro:
        return False, "Solo miembros de la misma comunidad pueden votar este envío."

    ya_voto = Voto.query.filter_by(envio_id=envio.id, usuario_votante_id=usuario_id).first()
    if ya_voto is not None:
        return False, "Ya votaste este envío."

    return True, None


def registrar_voto(usuario_votante: Usuario, envio: Envio, aprueba: bool) -> Voto:
    puede, motivo = usuario_puede_votar(usuario_votante.id, envio)
    if not puede:
        raise ReglaNegocioError(motivo)

    voto = Voto(envio_id=envio.id, usuario_votante_id=usuario_votante.id, aprueba=aprueba)
    db.session.add(voto)
    db.session.commit()

    _revisar_cierre_votacion(envio)
    return voto


def _revisar_cierre_votacion(envio: Envio) -> None:
    """Si el envío alcanzó el mínimo de votos positivos requeridos, se
    aprueba (y por lo tanto suma puntos automáticamente, porque el
    ranking se calcula en caliente sobre envíos aprobados). Si el
    envío ya no puede alcanzar el mínimo porque tiene demasiados votos
    negativos frente a los miembros restantes, no lo rechazamos
    automáticamente en este MVP: queda pendiente hasta juntar 3 votos
    positivos (mantiene la regla simple y explícita del enunciado)."""
    requeridos = current_app.config.get("VOTOS_POSITIVOS_REQUERIDOS", 3)
    positivos = Voto.query.filter_by(envio_id=envio.id, aprueba=True).count()

    if positivos >= requeridos and envio.estado == "pendiente":
        envio.estado = "aprobado"
        db.session.commit()


# ---------------------------------------------------------------------------
# Ranking / puntos (calculados en caliente sobre envíos aprobados)
# ---------------------------------------------------------------------------
def _query_puntos_por_usuario(comunidad_id: int, fecha_inicio: datetime, fecha_fin: datetime):
    """Suma de puntos_base de envíos aprobados de una comunidad, cuyo
    timestamp cae dentro de [fecha_inicio, fecha_fin), agrupado por
    usuario. Devuelve filas (usuario_id, puntos)."""
    return (
        db.session.query(Envio.usuario_id, func.coalesce(func.sum(TipoReto.puntos_base), 0).label("puntos"))
        .join(TipoReto, Envio.tipo_reto_id == TipoReto.id)
        .filter(TipoReto.comunidad_id == comunidad_id)
        .filter(Envio.estado == "aprobado")
        .filter(Envio.timestamp >= fecha_inicio)
        .filter(Envio.timestamp < fecha_fin)
        .group_by(Envio.usuario_id)
    )


def calcular_ranking_temporada(comunidad_id: int, fecha_inicio: datetime, fecha_fin: datetime) -> list[dict]:
    """Ranking de TODOS los miembros de la comunidad (incluye los que
    tienen 0 puntos), ordenado de mayor a menor puntaje. Empates se
    resuelven por orden de ingreso a la comunidad (más antiguo primero).
    """
    puntos_por_usuario = {
        usuario_id: puntos for usuario_id, puntos in _query_puntos_por_usuario(comunidad_id, fecha_inicio, fecha_fin)
    }

    membresias = (
        MembresiaComunidad.query.filter_by(comunidad_id=comunidad_id)
        .order_by(MembresiaComunidad.fecha_ingreso.asc())
        .all()
    )

    filas = [
        {"usuario": m.usuario, "puntos": puntos_por_usuario.get(m.usuario_id, 0)}
        for m in membresias
    ]
    filas.sort(key=lambda f: f["puntos"], reverse=True)

    for i, fila in enumerate(filas, start=1):
        fila["posicion"] = i

    return filas


def puntos_usuario_en_temporada(usuario_id: int, comunidad_id: int, fecha_inicio: datetime, fecha_fin: datetime) -> int:
    fila = (
        _query_puntos_por_usuario(comunidad_id, fecha_inicio, fecha_fin)
        .filter(Envio.usuario_id == usuario_id)
        .first()
    )
    return fila.puntos if fila else 0
