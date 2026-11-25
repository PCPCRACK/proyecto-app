"""
api/serializadores.py — convierte los modelos de core/modelo_eventos.py
a dicts serializables a JSON. Vive en api/ a propósito (core/ no debe
saber nada de cómo se expone hacia afuera, ni de JSON ni de HTTP).

Regla importante de privacidad: MembresiaComunidad.datos_extra_json
(donde vive la dirección autodeclarada de zona_geografica) NUNCA se
serializa acá — ningún endpoint debe exponerlo. Ver
tests/test_comunidades_http.py para la prueba que lo garantiza.
"""


def serializar_usuario_publico(usuario) -> dict:
    """Lo que puede ver cualquier miembro de una comunidad sobre otro
    usuario: nunca email, nunca dirección — solo lo que ya era público
    en el dashboard (nombre + avatar)."""
    return {
        "id": usuario.id,
        "nombre": usuario.nombre,
        "avatar": usuario.avatar_config_json,
    }


def serializar_usuario_propio(usuario) -> dict:
    """Lo que un usuario ve de sí mismo (respuesta de login/registro,
    o de /perfil-actual)."""
    return {
        "id": usuario.id,
        "nombre": usuario.nombre,
        "email": usuario.email,
        "avatar": usuario.avatar_config_json,
        "email_verificado": usuario.email_verificado,
        "fecha_registro": usuario.fecha_registro.isoformat(),
    }


def serializar_comunidad(comunidad) -> dict:
    return {
        "id": comunidad.id,
        "nombre": comunidad.nombre,
        "tipo": comunidad.tipo,
        "codigo_invitacion": comunidad.codigo_invitacion,
        "fecha_creacion": comunidad.fecha_creacion.isoformat(),
    }


def serializar_membresia(membresia, incluir_comunidad: bool = True) -> dict:
    data = {
        "id": membresia.id,
        "usuario_id": membresia.usuario_id,
        "comunidad_id": membresia.comunidad_id,
        "rol": membresia.rol,
        "es_admin": membresia.es_admin,
        "fecha_ingreso": membresia.fecha_ingreso.isoformat(),
    }
    if incluir_comunidad:
        data["comunidad"] = serializar_comunidad(membresia.comunidad)
    return data


def serializar_tipo_reto(reto) -> dict:
    return {
        "id": reto.id,
        "comunidad_id": reto.comunidad_id,
        "nombre": reto.nombre,
        "descripcion": reto.descripcion,
        "puntos_base": reto.puntos_base,
        "nivel_confianza": reto.nivel_confianza,
        "metodo_verificacion": reto.metodo_verificacion,
        "metrica_requerida": reto.metrica_requerida,
        "valor_objetivo": reto.valor_objetivo,
    }


def serializar_envio(envio, usuario_actual_id: int | None = None) -> dict:
    data = {
        "id": envio.id,
        "usuario": serializar_usuario_publico(envio.usuario),
        "tipo_reto_id": envio.tipo_reto_id,
        "tipo_reto_nombre": envio.tipo_reto.nombre,
        "foto_url": envio.foto_url,
        "timestamp": envio.timestamp.isoformat(),
        "estado": envio.estado,
        "votos_positivos": sum(1 for v in envio.votos if v.aprueba),
        "fuente_verificacion": envio.fuente_verificacion,
        "metrica_reportada": envio.metrica_reportada,
        "valor_reportado": envio.valor_reportado,
    }
    if usuario_actual_id is not None:
        data["es_propio"] = envio.usuario_id == usuario_actual_id
        data["ya_voto"] = any(v.usuario_votante_id == usuario_actual_id for v in envio.votos)
    return data


def serializar_publicacion_foro(publicacion, usuario_actual_id: int | None = None, es_admin: bool = False) -> dict:
    data = {
        "id": publicacion.id,
        "comunidad_id": publicacion.comunidad_id,
        "usuario": serializar_usuario_publico(publicacion.usuario),
        "texto": publicacion.texto,
        "foto_url": publicacion.foto_url,
        "timestamp": publicacion.timestamp.isoformat(),
    }
    if usuario_actual_id is not None:
        data["puede_borrar"] = es_admin or publicacion.usuario_id == usuario_actual_id
    return data


def serializar_temporada(temporada) -> dict:
    return {
        "id": temporada.id,
        "comunidad_id": temporada.comunidad_id,
        "fecha_inicio": temporada.fecha_inicio.isoformat(),
        "fecha_fin": temporada.fecha_fin.isoformat(),
        "estado": temporada.estado,
    }


def serializar_fila_ranking(fila: dict) -> dict:
    return {
        "usuario": serializar_usuario_publico(fila["usuario"]),
        "puntos": fila["puntos"],
        "posicion": fila["posicion"],
    }


def serializar_resultado_temporada(resultado, comunidad_nombre: str | None = None) -> dict:
    data = {
        "temporada_id": resultado.temporada_id,
        "usuario_id": resultado.usuario_id,
        "puntos_finales": resultado.puntos_finales,
        "posicion": resultado.posicion,
        "recompensa_otorgada": resultado.recompensa_otorgada,
    }
    if comunidad_nombre is not None:
        data["comunidad_nombre"] = comunidad_nombre
    return data
