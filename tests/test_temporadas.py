"""
tests/test_temporadas.py
==========================
Ciclo de vida de temporadas (core/temporadas.py): creación, cierre
manual (con archivado de resultados y medallas) y el cierre automático
masivo usado por el cron (cerrar_temporadas_vencidas).
"""
from datetime import timedelta

import pytest

from core.modelo_eventos import ResultadoTemporada, Temporada, ahora_utc
from core.motor_puntos import registrar_voto
from core.temporadas import (
    cerrar_temporada,
    cerrar_temporadas_vencidas,
    crear_temporada,
    obtener_temporada_activa,
)
from extensions import db
from tests.factories import agregar_miembro, crear_comunidad_con_admin, crear_envio, crear_tipo_reto, crear_usuario


def test_crear_temporada_usa_duracion_configurada(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)

    temporada = obtener_temporada_activa(comunidad.id)
    dias_config = app_ctx.config["DURACION_TEMPORADA_DIAS"]
    assert (temporada.fecha_fin - temporada.fecha_inicio).days == dias_config
    assert temporada.estado == "activa"


def test_obtener_temporada_activa_crea_una_si_no_existe(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    # crear_comunidad_con_admin ya crea una temporada; la cerramos para
    # dejar la comunidad sin ninguna activa y forzar la rama de creación.
    activa = obtener_temporada_activa(comunidad.id)
    activa.estado = "cerrada"
    db.session.commit()

    nueva = obtener_temporada_activa(comunidad.id)
    assert nueva.id != activa.id
    assert nueva.estado == "activa"


def test_cerrar_temporada_archiva_resultados_y_asigna_medallas(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    votantes = [crear_usuario(f"V{i}", f"v{i}@test.com") for i in range(3)]
    comunidad = crear_comunidad_con_admin(admin)
    for v in votantes:
        agregar_miembro(comunidad, v)
    reto = crear_tipo_reto(comunidad, puntos=10)
    envio = crear_envio(admin, reto)
    for v in votantes:
        registrar_voto(v, envio, aprueba=True)
    assert envio.estado == "aprobado"

    temporada = obtener_temporada_activa(comunidad.id)
    nueva_temporada = cerrar_temporada(temporada.id)

    temporada_cerrada = db.session.get(Temporada, temporada.id)
    assert temporada_cerrada.estado == "cerrada"

    resultados = ResultadoTemporada.query.filter_by(temporada_id=temporada.id).all()
    assert len(resultados) == 4  # admin + 3 votantes, todos miembros

    ganador = next(r for r in resultados if r.usuario_id == admin.id)
    assert ganador.puntos_finales == 10
    assert ganador.posicion == 1
    assert ganador.recompensa_otorgada == "oro"

    assert nueva_temporada.estado == "activa"
    assert nueva_temporada.comunidad_id == comunidad.id
    assert nueva_temporada.id != temporada.id


def test_cerrar_temporada_ya_cerrada_falla(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    temporada = obtener_temporada_activa(comunidad.id)
    cerrar_temporada(temporada.id)

    with pytest.raises(ValueError):
        cerrar_temporada(temporada.id)


def test_cerrar_temporadas_vencidas_solo_cierra_las_que_vencieron(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad_vencida = crear_comunidad_con_admin(admin, nombre="Vencida")
    comunidad_vigente = crear_comunidad_con_admin(admin, nombre="Vigente")

    temporada_vencida = obtener_temporada_activa(comunidad_vencida.id)
    temporada_vencida.fecha_fin = ahora_utc() - timedelta(hours=1)
    db.session.commit()

    temporada_vigente = obtener_temporada_activa(comunidad_vigente.id)

    cerradas = cerrar_temporadas_vencidas()

    assert len(cerradas) == 1
    assert db.session.get(Temporada, temporada_vencida.id).estado == "cerrada"
    assert db.session.get(Temporada, temporada_vigente.id).estado == "activa"


def test_cerrar_temporadas_vencidas_sin_vencidas_no_hace_nada(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    crear_comunidad_con_admin(admin)

    cerradas = cerrar_temporadas_vencidas()
    assert cerradas == []
