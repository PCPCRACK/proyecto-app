"""
tests/factories.py
====================
Helpers para crear datos de prueba directamente contra la BD (sin pasar
por HTTP), usados por los tests de core/ y adaptadores/. Deben llamarse
dentro de un contexto de aplicación (fixture app_ctx).
"""
import random
import string
import uuid

from extensions import db
from core.modelo_eventos import Comunidad, Envio, MembresiaComunidad, PublicacionForo, TipoReto, Usuario, ahora_utc
from core.temporadas import crear_temporada


def crear_usuario(nombre: str, email: str, password: str = "secreto6") -> Usuario:
    usuario = Usuario(nombre=nombre, email=email)
    usuario.set_password(password)
    db.session.add(usuario)
    db.session.commit()
    return usuario


def _codigo_aleatorio() -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=6))


def crear_comunidad_con_admin(admin: Usuario, nombre: str = "Comunidad de prueba", codigo: str | None = None) -> Comunidad:
    comunidad = Comunidad(nombre=nombre, tipo="grupo_codigo", codigo_invitacion=codigo or _codigo_aleatorio())
    db.session.add(comunidad)
    db.session.flush()
    db.session.add(MembresiaComunidad(usuario_id=admin.id, comunidad_id=comunidad.id, rol="admin"))
    db.session.commit()
    crear_temporada(comunidad.id)
    return comunidad


def agregar_miembro(comunidad: Comunidad, usuario: Usuario, rol: str = "miembro") -> MembresiaComunidad:
    membresia = MembresiaComunidad(usuario_id=usuario.id, comunidad_id=comunidad.id, rol=rol)
    db.session.add(membresia)
    db.session.commit()
    return membresia


def crear_tipo_reto(
    comunidad: Comunidad,
    nombre: str = "Reto de prueba",
    puntos: int = 10,
    nivel_confianza: str = "medio",
    metrica_requerida: str | None = None,
    valor_objetivo: float | None = None,
) -> TipoReto:
    reto = TipoReto(
        comunidad_id=comunidad.id,
        nombre=nombre,
        puntos_base=puntos,
        nivel_confianza=nivel_confianza,
        metodo_verificacion="salud_automatica" if nivel_confianza == "alto" else "votacion",
        metrica_requerida=metrica_requerida,
        valor_objetivo=valor_objetivo,
    )
    db.session.add(reto)
    db.session.commit()
    return reto


def crear_envio(usuario: Usuario, tipo_reto: TipoReto, estado: str = "pendiente", timestamp=None) -> Envio:
    envio = Envio(
        usuario_id=usuario.id,
        tipo_reto_id=tipo_reto.id,
        foto_url=str(uuid.uuid4()) + ".png",
        estado=estado,
        timestamp=timestamp or ahora_utc(),
    )
    db.session.add(envio)
    db.session.commit()
    return envio


def crear_publicacion_foro(
    usuario: Usuario, comunidad: Comunidad, texto: str = "Hola foro", timestamp=None
) -> PublicacionForo:
    publicacion = PublicacionForo(
        comunidad_id=comunidad.id,
        usuario_id=usuario.id,
        texto=texto,
        timestamp=timestamp or ahora_utc(),
    )
    db.session.add(publicacion)
    db.session.commit()
    return publicacion
