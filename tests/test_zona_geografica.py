"""
tests/test_zona_geografica.py
================================
Adaptador de comunidad geográfica (adaptadores/zona_geografica.py):
generación/validación del código postal, y que la dirección declarada
al unirse se guarde para uso interno pero nunca termine en ningún dato
que se muestre a otros miembros.
"""
import pytest

from adaptadores import obtener_adaptador
from adaptadores.base import CredencialInvalidaError
from core.modelo_eventos import MembresiaComunidad
from tests.factories import crear_usuario


def test_generar_credencial_exige_codigo_postal_numerico(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    adaptador = obtener_adaptador("zona_geografica")

    with pytest.raises(ValueError):
        adaptador.crear_comunidad(nombre="Chapinero Alto", creador=admin, codigo_postal="abc123")

    with pytest.raises(ValueError):
        adaptador.crear_comunidad(nombre="Chapinero Alto", creador=admin, codigo_postal="")


def test_crear_comunidad_geografica_guarda_codigo_postal_como_credencial(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    adaptador = obtener_adaptador("zona_geografica")

    comunidad = adaptador.crear_comunidad(nombre="Chapinero Alto", creador=admin, codigo_postal="110221")

    assert comunidad.tipo == "zona_geografica"
    assert comunidad.codigo_invitacion == "110221"


def test_no_se_puede_repetir_codigo_postal(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    adaptador = obtener_adaptador("zona_geografica")
    adaptador.crear_comunidad(nombre="Chapinero Alto", creador=admin, codigo_postal="110221")

    with pytest.raises(ValueError):
        adaptador.crear_comunidad(nombre="Otra zona con el mismo CP", creador=admin, codigo_postal="110221")


def test_unirse_con_codigo_postal_correcto_guarda_direccion_en_datos_extra(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    adaptador = obtener_adaptador("zona_geografica")
    comunidad = adaptador.crear_comunidad(nombre="Chapinero Alto", creador=admin, codigo_postal="110221")

    membresia = adaptador.unirse(comunidad, beto, "110221", direccion="Calle 45 #12-30, Bogotá")

    assert membresia.rol == "miembro"
    assert membresia.datos_extra_json == {"direccion": "Calle 45 #12-30, Bogotá"}


def test_unirse_con_codigo_postal_incorrecto_falla(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    adaptador = obtener_adaptador("zona_geografica")
    comunidad = adaptador.crear_comunidad(nombre="Chapinero Alto", creador=admin, codigo_postal="110221")

    with pytest.raises(CredencialInvalidaError):
        adaptador.unirse(comunidad, beto, "999999", direccion="Calle falsa 123")

    total = MembresiaComunidad.query.filter_by(usuario_id=beto.id, comunidad_id=comunidad.id).count()
    assert total == 0


def test_grupo_codigo_no_guarda_datos_extra(app_ctx):
    """El adaptador original no se ve afectado por el nuevo hook: sigue
    sin guardar nada en datos_extra_json."""
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    adaptador = obtener_adaptador("grupo_codigo")
    comunidad = adaptador.crear_comunidad(nombre="Amigos", creador=admin)

    membresia = adaptador.unirse(comunidad, beto, comunidad.codigo_invitacion)

    assert membresia.datos_extra_json == {}
