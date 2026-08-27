"""
tests/test_comunidades_background.py
=======================================
Cierre de temporada en background (api/comunidades.py): la vista HTTP
corre síncrono bajo TESTING (ver comentario en la vista), así que acá
se prueba el hilo de verdad llamando directamente a
_iniciar_cierre_en_background() y esperándolo con .join() — determinista,
sin sleeps ni polling.
"""
from api.comunidades import _iniciar_cierre_en_background
from core.modelo_eventos import ResultadoTemporada, Temporada
from core.temporadas import obtener_temporada_activa
from extensions import db
from tests.factories import crear_comunidad_con_admin, crear_envio, crear_tipo_reto, crear_usuario


def test_cierre_en_background_archiva_resultados_y_crea_temporada_nueva(app_ctx):
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)
    reto = crear_tipo_reto(comunidad, puntos=10)
    crear_envio(admin, reto, estado="aprobado")

    temporada = obtener_temporada_activa(comunidad.id)
    temporada.estado = "cerrando"
    db.session.commit()

    hilo = _iniciar_cierre_en_background(app_ctx, temporada.id)
    hilo.join(timeout=5)
    assert not hilo.is_alive()

    # El hilo de background usa su propia sesión (su propio app_context);
    # la sesión del hilo principal todavía tiene en su identity map la
    # versión vieja del objeto `temporada` y no la refresca sola.
    db.session.expire_all()

    cerrada = db.session.get(Temporada, temporada.id)
    assert cerrada.estado == "cerrada"

    resultados = ResultadoTemporada.query.filter_by(temporada_id=temporada.id).all()
    assert len(resultados) == 1
    assert resultados[0].puntos_finales == 10
    assert resultados[0].recompensa_otorgada == "oro"

    nueva = obtener_temporada_activa(comunidad.id)
    assert nueva.id != temporada.id
    assert nueva.estado == "activa"


def test_obtener_temporada_activa_no_crea_otra_mientras_esta_cerrando(app_ctx):
    """Mientras el hilo de background todavía no terminó, la temporada
    en estado 'cerrando' debe seguir siendo la 'vigente' — si
    obtener_temporada_activa() no la reconociera, crearía una segunda
    temporada activa en paralelo, duplicando el rango de fechas."""
    admin = crear_usuario("Ana", "ana@test.com")
    comunidad = crear_comunidad_con_admin(admin)

    temporada = obtener_temporada_activa(comunidad.id)
    temporada.estado = "cerrando"
    db.session.commit()

    vigente = obtener_temporada_activa(comunidad.id)
    assert vigente.id == temporada.id

    total_temporadas = Temporada.query.filter_by(comunidad_id=comunidad.id).count()
    assert total_temporadas == 1
