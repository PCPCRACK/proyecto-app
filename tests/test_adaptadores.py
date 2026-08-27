"""
tests/test_adaptadores.py
============================
Contrato de ComunidadAdapterBase y su única implementación concreta
(GrupoCodigoAdapter): generación/validación de credenciales, y el
comportamiento común crear_comunidad()/unirse().
"""
import pytest

from adaptadores import obtener_adaptador
from adaptadores.base import CredencialInvalidaError
from adaptadores.grupo_codigo import ALFABETO, LONGITUD_CODIGO, GrupoCodigoAdapter
from core.modelo_eventos import MembresiaComunidad, Temporada
from tests.factories import crear_usuario


def test_obtener_adaptador_tipo_desconocido_falla(app_ctx):
    with pytest.raises(ValueError):
        obtener_adaptador("tipo_que_no_existe")


def test_generar_credencial_tiene_formato_esperado(app_ctx):
    adaptador = GrupoCodigoAdapter()
    codigo = adaptador.generar_credencial_acceso()
    assert len(codigo) == LONGITUD_CODIGO
    assert all(c in ALFABETO for c in codigo)


def test_validar_credencial_es_insensible_a_mayusculas_y_espacios(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    adaptador = obtener_adaptador("grupo_codigo")
    comunidad = adaptador.crear_comunidad(nombre="Amigos", creador=admin)

    assert adaptador.validar_credencial(comunidad, f"  {comunidad.codigo_invitacion.lower()}  ") is True
    assert adaptador.validar_credencial(comunidad, "código-incorrecto") is False
    assert adaptador.validar_credencial(comunidad, "") is False


def test_crear_comunidad_deja_al_creador_como_admin_y_con_temporada(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    adaptador = obtener_adaptador("grupo_codigo")
    comunidad = adaptador.crear_comunidad(nombre="Amigos", creador=admin)

    membresia = MembresiaComunidad.query.filter_by(usuario_id=admin.id, comunidad_id=comunidad.id).first()
    assert membresia is not None
    assert membresia.es_admin is True

    temporadas = Temporada.query.filter_by(comunidad_id=comunidad.id).all()
    assert len(temporadas) == 1
    assert temporadas[0].estado == "activa"


def test_unirse_con_credencial_valida_crea_membresia_de_miembro(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    adaptador = obtener_adaptador("grupo_codigo")
    comunidad = adaptador.crear_comunidad(nombre="Amigos", creador=admin)

    membresia = adaptador.unirse(comunidad, beto, comunidad.codigo_invitacion)

    assert membresia.rol == "miembro"
    assert membresia.es_admin is False


def test_unirse_con_credencial_invalida_falla(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    adaptador = obtener_adaptador("grupo_codigo")
    comunidad = adaptador.crear_comunidad(nombre="Amigos", creador=admin)

    with pytest.raises(CredencialInvalidaError):
        adaptador.unirse(comunidad, beto, "codigo-que-no-es")


def test_unirse_dos_veces_no_duplica_membresia(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    beto = crear_usuario("Beto", "beto@test.com")
    adaptador = obtener_adaptador("grupo_codigo")
    comunidad = adaptador.crear_comunidad(nombre="Amigos", creador=admin)

    primera = adaptador.unirse(comunidad, beto, comunidad.codigo_invitacion)
    segunda = adaptador.unirse(comunidad, beto, comunidad.codigo_invitacion)

    assert primera.id == segunda.id
    total = MembresiaComunidad.query.filter_by(usuario_id=beto.id, comunidad_id=comunidad.id).count()
    assert total == 1
