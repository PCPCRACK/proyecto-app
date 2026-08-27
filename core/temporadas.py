"""
core/temporadas.py
====================
Ciclo de vida de las temporadas: obtener/crear la temporada activa de
una comunidad, y cerrarla (archivar resultados + arrancar la siguiente
en 0 puntos).

Importante: los puntos "arrancan en 0" en la temporada nueva de forma
automática, porque el ranking se calcula en caliente sobre envíos con
timestamp dentro del rango [fecha_inicio, fecha_fin) de la temporada
(ver core/motor_puntos.py). No hay ningún contador que resetear.
"""
from datetime import timedelta

from flask import current_app

from extensions import db
from core.modelo_eventos import Comunidad, Temporada, ResultadoTemporada, ahora_utc
from core.motor_puntos import calcular_ranking_temporada

MEDALLAS = {1: "oro", 2: "plata", 3: "bronce"}


def obtener_temporada_activa(comunidad_id: int) -> Temporada:
    """Devuelve la temporada 'vigente' de la comunidad: la activa, o la
    que está "cerrando" en background si el cierre está en curso (para
    no crear una temporada nueva de más mientras el hilo de background
    todavía no terminó — ver api/comunidades.cerrar_temporada). Si por
    algún motivo no existe ninguna (p.ej. comunidad recién creada), la
    crea."""
    temporada = (
        Temporada.query.filter(
            Temporada.comunidad_id == comunidad_id, Temporada.estado.in_(["activa", "cerrando"])
        )
        .order_by(Temporada.fecha_inicio.desc())
        .first()
    )
    if temporada is None:
        temporada = crear_temporada(comunidad_id)
    return temporada


def crear_temporada(comunidad_id: int, fecha_inicio=None) -> Temporada:
    duracion_dias = current_app.config.get("DURACION_TEMPORADA_DIAS", 30)
    inicio = fecha_inicio or ahora_utc()
    temporada = Temporada(
        comunidad_id=comunidad_id,
        fecha_inicio=inicio,
        fecha_fin=inicio + timedelta(days=duracion_dias),
        estado="activa",
    )
    db.session.add(temporada)
    db.session.commit()
    return temporada


def cerrar_temporada(temporada_id: int) -> Temporada:
    """Cierra una temporada activa:
    1. Calcula el ranking final con los puntos acumulados en su rango.
    2. Guarda un ResultadoTemporada por cada miembro (histórico, nunca
       se borra) y asigna oro/plata/bronce al top 3.
    3. Marca la temporada como 'cerrada'.
    4. Crea la temporada siguiente (arranca en 0 puntos automáticamente).
    """
    temporada = Temporada.query.get_or_404(temporada_id)
    if temporada.estado == "cerrada":
        raise ValueError("Esta temporada ya está cerrada.")

    fecha_cierre = ahora_utc()
    ranking = calcular_ranking_temporada(temporada.comunidad_id, temporada.fecha_inicio, fecha_cierre)

    for fila in ranking:
        resultado = ResultadoTemporada(
            temporada_id=temporada.id,
            usuario_id=fila["usuario"].id,
            puntos_finales=fila["puntos"],
            posicion=fila["posicion"],
            recompensa_otorgada=MEDALLAS.get(fila["posicion"]),
        )
        db.session.add(resultado)

    temporada.estado = "cerrada"
    temporada.fecha_fin = fecha_cierre
    db.session.commit()

    nueva_temporada = crear_temporada(temporada.comunidad_id, fecha_inicio=fecha_cierre)
    return nueva_temporada


def cerrar_temporadas_vencidas() -> list[Temporada]:
    """Cierra automáticamente toda temporada activa cuya fecha_fin ya
    pasó. Pensada para ser llamada periódicamente por el cron en
    proceso (ver _iniciar_cron_temporadas en app.py) en vez de esperar
    a que un admin apriete el botón manual."""
    vencidas = Temporada.query.filter(
        Temporada.estado == "activa", Temporada.fecha_fin <= ahora_utc()
    ).all()
    return [cerrar_temporada(temporada.id) for temporada in vencidas]
