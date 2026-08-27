"""
tests/test_motor_puntos.py
============================
Reglas de negocio de envíos, votación y ranking (core/motor_puntos.py):
límite anti-abuso de 24h, quién puede votar qué, aprobación automática
al 3er voto positivo, y cálculo del ranking en caliente.
"""
from datetime import timedelta

import pytest

from core.modelo_eventos import ahora_utc
from core.motor_puntos import (
    ReglaNegocioError,
    calcular_ranking_temporada,
    crear_envio,
    puntos_usuario_en_temporada,
    registrar_voto,
    usuario_puede_enviar,
    usuario_puede_votar,
)
from tests.factories import (
    agregar_miembro,
    crear_comunidad_con_admin,
    crear_envio as factory_crear_envio,
    crear_tipo_reto,
    crear_usuario,
)


def test_usuario_puede_enviar_primera_vez(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad)

    puede, motivo = usuario_puede_enviar(admin.id, reto.id)
    assert puede is True
    assert motivo is None


def test_usuario_no_puede_enviar_dos_veces_en_24h(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad)

    crear_envio(admin, reto, "foto.png")

    puede, motivo = usuario_puede_enviar(admin.id, reto.id)
    assert puede is False
    assert "últimas 24h" in motivo

    with pytest.raises(ReglaNegocioError):
        crear_envio(admin, reto, "foto2.png")


def test_usuario_puede_enviar_de_nuevo_despues_del_limite(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad)

    hace_25h = ahora_utc() - timedelta(hours=25)
    factory_crear_envio(admin, reto, estado="aprobado", timestamp=hace_25h)

    puede, motivo = usuario_puede_enviar(admin.id, reto.id)
    assert puede is True
    assert motivo is None


def test_no_se_puede_votar_el_propio_envio(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad)
    envio = factory_crear_envio(admin, reto)

    puede, motivo = usuario_puede_votar(admin.id, envio)
    assert puede is False
    assert "propio envío" in motivo


def test_no_miembro_no_puede_votar(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    ajeno = crear_usuario("Zoe", "zoe@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad)
    envio = factory_crear_envio(admin, reto)

    puede, motivo = usuario_puede_votar(ajeno.id, envio)
    assert puede is False
    assert "misma comunidad" in motivo


def test_no_se_puede_votar_dos_veces(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    agregar_miembro(comunidad, beto)
    reto = crear_tipo_reto(comunidad)
    envio = factory_crear_envio(admin, reto)

    registrar_voto(beto, envio, aprueba=True)

    puede, motivo = usuario_puede_votar(beto.id, envio)
    assert puede is False
    assert "ya votaste" in motivo.lower()


def test_envio_se_aprueba_automaticamente_al_tercer_voto_positivo(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    votantes = [crear_usuario(f"V{i}", f"v{i}@test.com") for i in range(3)]
    comunidad = crear_comunidad_con_admin(admin)
    for v in votantes:
        agregar_miembro(comunidad, v)
    reto = crear_tipo_reto(comunidad, puntos=10)
    envio = factory_crear_envio(admin, reto)

    registrar_voto(votantes[0], envio, aprueba=True)
    assert envio.estado == "pendiente"
    registrar_voto(votantes[1], envio, aprueba=True)
    assert envio.estado == "pendiente"
    registrar_voto(votantes[2], envio, aprueba=True)
    assert envio.estado == "aprobado"


def test_votar_envio_no_pendiente_falla(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    agregar_miembro(comunidad, beto)
    reto = crear_tipo_reto(comunidad)
    envio = factory_crear_envio(admin, reto, estado="aprobado")

    puede, motivo = usuario_puede_votar(beto.id, envio)
    assert puede is False
    assert "no admite más votos" in motivo


def test_ranking_incluye_miembros_con_cero_puntos(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    sin_envios = crear_usuario("Beto", "beto@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    agregar_miembro(comunidad, sin_envios)
    reto = crear_tipo_reto(comunidad, puntos=10)
    factory_crear_envio(admin, reto, estado="aprobado")

    temporada_inicio = ahora_utc() - timedelta(days=1)
    temporada_fin = ahora_utc() + timedelta(days=1)
    ranking = calcular_ranking_temporada(comunidad.id, temporada_inicio, temporada_fin)

    puntos_por_id = {fila["usuario"].id: fila["puntos"] for fila in ranking}
    assert puntos_por_id[admin.id] == 10
    assert puntos_por_id[sin_envios.id] == 0
    assert len(ranking) == 2


def test_ranking_desempata_por_orden_de_ingreso(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    # segundo es agregado después, con los mismos 0 puntos que admin
    segundo = crear_usuario("Beto", "beto@test.com")
    agregar_miembro(comunidad, segundo)

    inicio = ahora_utc() - timedelta(days=1)
    fin = ahora_utc() + timedelta(days=1)
    ranking = calcular_ranking_temporada(comunidad.id, inicio, fin)

    assert [f["usuario"].id for f in ranking] == [admin.id, segundo.id]
    assert [f["posicion"] for f in ranking] == [1, 2]


def test_puntos_usuario_en_temporada_sin_envios_es_cero(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)

    inicio = ahora_utc() - timedelta(days=1)
    fin = ahora_utc() + timedelta(days=1)
    assert puntos_usuario_en_temporada(admin.id, comunidad.id, inicio, fin) == 0
