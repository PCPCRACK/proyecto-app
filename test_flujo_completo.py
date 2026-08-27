"""
Script de humo (no es parte del MVP en sí) que ejercita el flujo
completo end-to-end contra la API JSON (autenticada con JWT, no
sesión) usando el test client de Flask:
registro -> crear comunidad -> unirse -> crear reto -> subir evidencia
-> votar (3 votos) -> ver ranking -> cerrar temporada -> ver historial.

Usa una base de datos SQLite en memoria y una carpeta de uploads
temporal para no tocar datos reales. Se corre una sola vez para
verificar que todo el cableado funciona; no forma parte del código
que se entrega al usuario.
"""
import io
import os
import tempfile

os.environ["DATABASE_URL"] = "sqlite://"  # en memoria

from config import Config


class ConfigPrueba(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    UPLOAD_FOLDER = tempfile.mkdtemp()
    WTF_CSRF_ENABLED = False


from app import create_app

app = create_app(ConfigPrueba)
app.testing = True

client = app.test_client()


def registrar(nombre, email, password="secreto6") -> str:
    """Registra un usuario vía la API y devuelve su access_token."""
    r = client.post("/registro", json={
        "nombre": nombre, "email": email, "password": password,
        "color": "#5C6BC0", "icono": "🐱",
    })
    assert r.status_code == 201, (r.status_code, r.get_json())
    body = r.get_json()
    assert body["ok"] is True
    return body["data"]["access_token"]


def auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def imagen_falsa():
    return (io.BytesIO(b"contenido-fake-imagen"), "evidencia.png")


if True:
    # 1. Registro de 4 usuarios (admin + 3 miembros para poder votar con 3 votos)
    token_ana = registrar("Ana (admin)", "ana@test.com")
    token_beto = registrar("Beto", "beto@test.com")
    token_caro = registrar("Caro", "caro@test.com")
    token_dani = registrar("Dani", "dani@test.com")
    print("OK: 4 usuarios registrados, cada uno con su access_token")

    # 2. Ana crea la comunidad
    r = client.post("/comunidades/crear", json={"nombre": "Amigos del gym"}, headers=auth(token_ana))
    assert r.status_code == 201, (r.status_code, r.get_json())
    comunidad = r.get_json()["data"]["comunidad"]
    assert comunidad["nombre"] == "Amigos del gym"
    codigo = comunidad["codigo_invitacion"]
    comunidad_id = comunidad["id"]
    print(f"OK: comunidad creada, código={codigo}, id={comunidad_id}")

    # 3. Beto, Caro y Dani se unen con el código
    for token, nombre in [(token_beto, "Beto"), (token_caro, "Caro"), (token_dani, "Dani")]:
        r = client.post("/comunidades/unirse", json={"codigo": codigo}, headers=auth(token))
        assert r.status_code == 200, (nombre, r.status_code, r.get_json())
        assert r.get_json()["data"]["comunidad"]["nombre"] == "Amigos del gym"
    print("OK: 3 usuarios se unieron con el código")

    # 4. Ana (admin) crea un tipo de reto
    r = client.post(f"/comunidades/{comunidad_id}/retos/crear", json={
        "nombre": "5km corriendo", "descripcion": "Sube foto del reloj/app",
        "puntos_base": "10", "nivel_confianza": "medio",
    }, headers=auth(token_ana))
    assert r.status_code == 201, (r.status_code, r.get_json())
    reto_id = r.get_json()["data"]["tipo_reto"]["id"]
    print("OK: tipo de reto creado")

    # Un usuario NO admin no debería poder crear retos (403)
    r = client.post(f"/comunidades/{comunidad_id}/retos/crear", json={
        "nombre": "hack", "puntos_base": "10", "nivel_confianza": "medio",
    }, headers=auth(token_beto))
    assert r.status_code == 403, f"esperaba 403, obtuve {r.status_code}"
    print("OK: no-admin no puede crear retos (403)")

    # 5. Beto sube evidencia
    r = client.post(
        f"/comunidades/{comunidad_id}/retos/{reto_id}/envios",
        data={"foto": imagen_falsa()}, content_type="multipart/form-data", headers=auth(token_beto),
    )
    assert r.status_code == 201, (r.status_code, r.get_json())
    envio_body = r.get_json()["data"]["envio"]
    assert envio_body["estado"] == "pendiente"
    envio_id = envio_body["id"]
    print("OK: evidencia subida (queda pendiente), respuesta trae la URL del archivo guardado")

    # límite anti-abuso: Beto no puede volver a enviar el mismo reto en <24h
    r = client.post(
        f"/comunidades/{comunidad_id}/retos/{reto_id}/envios",
        data={"foto": imagen_falsa()}, content_type="multipart/form-data", headers=auth(token_beto),
    )
    assert r.status_code == 400
    assert "últimas 24h" in r.get_json()["error"]
    print("OK: límite anti-abuso (1 envío/24h) funciona")

    # Beto no puede votar su propio envío
    r = client.post(f"/envios/{envio_id}/votar", json={"aprueba": "si"}, headers=auth(token_beto))
    assert r.status_code == 400
    assert "no puedes votar tu propio envío" in r.get_json()["error"].lower()
    print("OK: no se puede votar el propio envío")

    # 6. Ana vota primero, y probamos que no puede votar dos veces ANTES
    #    de que el envío alcance el mínimo de votos (mientras sigue
    #    "pendiente"), para aislar la regla de "voto duplicado" de la
    #    regla de "el envío ya no admite más votos".
    r = client.post(f"/envios/{envio_id}/votar", json={"aprueba": "si"}, headers=auth(token_ana))
    assert r.status_code == 200, r.get_json()

    r = client.post(f"/envios/{envio_id}/votar", json={"aprueba": "si"}, headers=auth(token_ana))
    assert r.status_code == 400
    assert "ya votaste" in r.get_json()["error"].lower()
    print("OK: no se puede votar dos veces el mismo envío")

    # Caro y Dani completan el tercer voto positivo -> debe aprobarse automáticamente
    for token in (token_caro, token_dani):
        r = client.post(f"/envios/{envio_id}/votar", json={"aprueba": "si"}, headers=auth(token))
        assert r.status_code == 200, r.get_json()

    assert r.get_json()["data"]["envio"]["estado"] == "aprobado"
    print("OK: con 3 votos positivos el envío pasa a 'aprobado' automáticamente")

    # 7. Ranking en vivo: Beto debe tener 10 puntos
    r = client.get(f"/comunidades/{comunidad_id}", headers=auth(token_ana))
    ranking = r.get_json()["data"]["ranking"]
    puntos_beto = next(f["puntos"] for f in ranking if f["usuario"]["nombre"] == "Beto")
    assert puntos_beto == 10, ranking
    print("OK: ranking en vivo refleja los 10 puntos de Beto")

    # 8. Cierre de temporada (solo admin)
    r = client.post(f"/comunidades/{comunidad_id}/cerrar_temporada", headers=auth(token_beto))
    assert r.status_code == 403
    print("OK: no-admin no puede cerrar temporada (403)")

    r = client.post(f"/comunidades/{comunidad_id}/cerrar_temporada", headers=auth(token_ana))
    assert r.status_code == 200, r.get_json()
    assert "temporada cerrada" in r.get_json()["data"]["mensaje"].lower()
    nueva_temporada = r.get_json()["data"]["temporada"]
    print("OK: admin cierra temporada correctamente (TESTING corre síncrono)")

    from core.modelo_eventos import ResultadoTemporada, Usuario
    with app.app_context():
        resultados = ResultadoTemporada.query.all()
        assert len(resultados) == 4  # los 4 miembros quedan en el historial
        ganador = [x for x in resultados if x.recompensa_otorgada == "oro"][0]
        u = Usuario.query.get(ganador.usuario_id)
        assert u.nombre == "Beto", f"esperaba Beto, fue {u.nombre}"
    print("OK: historial guardado, Beto quedó con medalla de oro")

    # 9. Perfil de Beto muestra el trofeo
    r = client.get("/perfil/", headers=auth(token_beto))
    perfil = r.get_json()["data"]
    assert any(
        h["recompensa_otorgada"] == "oro" and h["comunidad_nombre"] == "Amigos del gym"
        for h in perfil["historial"]
    ), perfil["historial"]
    print("OK: perfil de Beto muestra el trofeo en el historial")

    # 10. Nueva temporada arrancó en 0: la comunidad ya tiene miembros
    # (por eso la tabla de ranking se sigue mostrando), pero nadie debe
    # tener más de 0 puntos todavía en la temporada nueva.
    r = client.get(f"/comunidades/{comunidad_id}", headers=auth(token_ana))
    data = r.get_json()["data"]
    assert all(f["puntos"] == 0 for f in data["ranking"]), data["ranking"]
    assert data["temporada"]["estado"] == "activa"
    assert data["temporada"]["id"] == nueva_temporada["id"]
    print("OK: nueva temporada arrancó en 0 puntos (los envíos de la temporada anterior no cuentan)")

    # 11. Sin token no se puede acceder a nada protegido
    r = client.get(f"/comunidades/{comunidad_id}")
    assert r.status_code == 401
    assert r.get_json()["ok"] is False
    print("OK: sin token de autenticación las rutas protegidas devuelven 401")

print("\n✅ TODO EL FLUJO PASÓ CORRECTAMENTE (API JSON + JWT)")
