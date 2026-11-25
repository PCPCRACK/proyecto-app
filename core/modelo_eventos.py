"""
core/modelo_eventos.py
=======================
Modelo canónico de datos de la app. Todas las demás capas (adaptadores,
motor de puntos, temporadas, api) trabajan sobre estas mismas tablas: no
hay una "vista" distinta por tipo de comunidad ni por tipo de reto, para
que el sistema escale a nuevos tipos sin duplicar esquema.

Notas de diseño:
- Los puntos de un usuario en la temporada ACTIVA no se guardan en una
  columna aparte: se calculan en caliente (ver core/motor_puntos.py) a
  partir de los Envio aprobados cuyo timestamp cae dentro del rango de
  la temporada. Esto evita tener que "resetear" un contador manualmente
  y hace que el cierre de temporada sea barato (no hay que poner nada
  en 0, la temporada nueva simplemente no tiene envíos todavía).
- ResultadoTemporada sí es una tabla física: es el historial permanente
  (el "cuadro de trofeos") y nunca se borra.
"""
from datetime import datetime, timezone

from flask_login import UserMixin

from extensions import db


def ahora_utc():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Usuario
# ---------------------------------------------------------------------------
class Usuario(db.Model, UserMixin):
    __tablename__ = "usuario"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)

    # Campos añadidos sobre el mínimo pedido para soportar login por
    # sesión (decisión tomada con el usuario): email + password_hash.
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)

    avatar_config_json = db.Column(db.JSON, nullable=False, default=dict)
    fecha_registro = db.Column(db.DateTime, nullable=False, default=ahora_utc)

    # No bloquea el uso de la app (el MVP no lo exige), solo se muestra
    # como aviso hasta que el usuario confirma el link enviado a su
    # email (ver core/emails.py y api/auth.py).
    email_verificado = db.Column(db.Boolean, nullable=False, default=False)

    membresias = db.relationship(
        "MembresiaComunidad", back_populates="usuario", cascade="all, delete-orphan"
    )
    envios = db.relationship("Envio", back_populates="usuario", cascade="all, delete-orphan")
    votos = db.relationship("Voto", back_populates="usuario_votante", cascade="all, delete-orphan")
    resultados = db.relationship("ResultadoTemporada", back_populates="usuario")
    publicaciones_foro = db.relationship(
        "PublicacionForo", back_populates="usuario", cascade="all, delete-orphan"
    )

    def set_password(self, password_plano: str) -> None:
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(password_plano)

    def check_password(self, password_plano: str) -> bool:
        from werkzeug.security import check_password_hash

        return check_password_hash(self.password_hash, password_plano)

    def __repr__(self):
        return f"<Usuario {self.id} {self.nombre}>"


# ---------------------------------------------------------------------------
# Comunidad
# ---------------------------------------------------------------------------
class Comunidad(db.Model):
    __tablename__ = "comunidad"

    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(120), nullable=False)
    # "tipo" identifica qué adaptador (adaptadores/base.py) gobierna esta
    # comunidad. Único valor soportado hoy: "grupo_codigo".
    tipo = db.Column(db.String(50), nullable=False, default="grupo_codigo")
    codigo_invitacion = db.Column(db.String(20), unique=True, nullable=False, index=True)
    fecha_creacion = db.Column(db.DateTime, nullable=False, default=ahora_utc)

    membresias = db.relationship(
        "MembresiaComunidad", back_populates="comunidad", cascade="all, delete-orphan"
    )
    tipos_reto = db.relationship("TipoReto", back_populates="comunidad", cascade="all, delete-orphan")
    temporadas = db.relationship("Temporada", back_populates="comunidad", cascade="all, delete-orphan")
    publicaciones_foro = db.relationship(
        "PublicacionForo", back_populates="comunidad", cascade="all, delete-orphan"
    )

    def __repr__(self):
        return f"<Comunidad {self.id} {self.nombre} ({self.codigo_invitacion})>"


# ---------------------------------------------------------------------------
# MembresiaComunidad
# ---------------------------------------------------------------------------
class MembresiaComunidad(db.Model):
    __tablename__ = "membresia_comunidad"
    __table_args__ = (
        db.UniqueConstraint("usuario_id", "comunidad_id", name="uq_membresia_usuario_comunidad"),
    )

    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"), nullable=False)
    comunidad_id = db.Column(db.Integer, db.ForeignKey("comunidad.id"), nullable=False)
    fecha_ingreso = db.Column(db.DateTime, nullable=False, default=ahora_utc)

    # Campo añadido sobre el mínimo pedido (decisión tomada con el
    # usuario): permite varios admins por comunidad y futura cesión de rol.
    rol = db.Column(db.String(20), nullable=False, default="miembro")  # "admin" | "miembro"

    # Datos propios de CADA adaptador sobre esta membresía en particular
    # (ver adaptadores/base.py: ComunidadAdapterBase.datos_extra_membresia).
    # Para "zona_geografica" guarda {"direccion": "..."} — la dirección
    # autodeclarada al unirse, usada solo para verificar el código postal
    # en el momento de unirse. NUNCA se expone en ninguna plantilla ni a
    # otros miembros: lo único visible de un miembro para el resto de la
    # comunidad es su nombre + avatar, igual que en cualquier otro tipo.
    datos_extra_json = db.Column(db.JSON, nullable=False, default=dict)

    usuario = db.relationship("Usuario", back_populates="membresias")
    comunidad = db.relationship("Comunidad", back_populates="membresias")

    @property
    def es_admin(self) -> bool:
        return self.rol == "admin"

    def __repr__(self):
        return f"<Membresia u={self.usuario_id} c={self.comunidad_id} rol={self.rol}>"


# ---------------------------------------------------------------------------
# TipoReto
# ---------------------------------------------------------------------------
class TipoReto(db.Model):
    __tablename__ = "tipo_reto"

    id = db.Column(db.Integer, primary_key=True)
    comunidad_id = db.Column(db.Integer, db.ForeignKey("comunidad.id"), nullable=False)
    nombre = db.Column(db.String(120), nullable=False)
    descripcion = db.Column(db.Text, nullable=True)
    puntos_base = db.Column(db.Integer, nullable=False)
    nivel_confianza = db.Column(db.String(10), nullable=False, default="medio")  # alto|medio|bajo
    # "votacion" (evidencia + votos, el original) o "salud_automatica"
    # (ver core/verificadores/) — se elige solo a partir de
    # nivel_confianza al crear el reto (api/retos.py), no es un campo
    # libre: "alto" es hoy el único nivel que dispara verificación
    # automática.
    metodo_verificacion = db.Column(db.String(20), nullable=False, default="votacion")

    # Solo tienen sentido cuando metodo_verificacion="salud_automatica"
    # (nivel_confianza="alto"). metrica_requerida es uno de
    # core.verificadores.base.METRICAS_CONOCIDAS (ej. "pasos");
    # valor_objetivo es el umbral que hay que alcanzar o superar
    # (ej. 10000). Quedan en None para retos por votación.
    metrica_requerida = db.Column(db.String(30), nullable=True)
    valor_objetivo = db.Column(db.Float, nullable=True)

    comunidad = db.relationship("Comunidad", back_populates="tipos_reto")
    envios = db.relationship("Envio", back_populates="tipo_reto", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<TipoReto {self.id} {self.nombre} (+{self.puntos_base})>"


# ---------------------------------------------------------------------------
# Envio
# ---------------------------------------------------------------------------
class Envio(db.Model):
    __tablename__ = "envio"

    id = db.Column(db.Integer, primary_key=True)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"), nullable=False)
    tipo_reto_id = db.Column(db.Integer, db.ForeignKey("tipo_reto.id"), nullable=False)
    # Nullable porque un envío verificado por salud no tiene foto (ver
    # fuente_verificacion abajo) — para el flujo original de
    # evidencia+votación sigue siendo obligatoria (api/envios.py la exige).
    foto_url = db.Column(db.String(300), nullable=True)
    # timestamp + usuario_id quedan siempre guardados para poder auditar
    # patrones sospechosos más adelante (regla de negocio #3 del MVP).
    timestamp = db.Column(db.DateTime, nullable=False, default=ahora_utc, index=True)
    estado = db.Column(db.String(20), nullable=False, default="pendiente")  # pendiente|aprobado|rechazado

    # Quedan en None para el flujo original (evidencia + votación).
    # Cuando el envío viene de un verificador automático (ver
    # core/verificadores/), guardan de dónde salió el dato y qué se
    # reportó — es lo que pide el punto de "auditar después si hace
    # falta": nunca confiamos ciegamente, queda constancia de la fuente.
    fuente_verificacion = db.Column(db.String(30), nullable=True)  # ej. "health_connect"
    metrica_reportada = db.Column(db.String(30), nullable=True)
    valor_reportado = db.Column(db.Float, nullable=True)

    usuario = db.relationship("Usuario", back_populates="envios")
    tipo_reto = db.relationship("TipoReto", back_populates="envios")
    votos = db.relationship("Voto", back_populates="envio", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Envio {self.id} u={self.usuario_id} reto={self.tipo_reto_id} estado={self.estado}>"


# ---------------------------------------------------------------------------
# Voto
# ---------------------------------------------------------------------------
class Voto(db.Model):
    __tablename__ = "voto"
    __table_args__ = (
        db.UniqueConstraint("envio_id", "usuario_votante_id", name="uq_voto_envio_usuario"),
    )

    id = db.Column(db.Integer, primary_key=True)
    envio_id = db.Column(db.Integer, db.ForeignKey("envio.id"), nullable=False)
    usuario_votante_id = db.Column(db.Integer, db.ForeignKey("usuario.id"), nullable=False)
    aprueba = db.Column(db.Boolean, nullable=False)
    timestamp = db.Column(db.DateTime, nullable=False, default=ahora_utc)

    envio = db.relationship("Envio", back_populates="votos")
    usuario_votante = db.relationship("Usuario", back_populates="votos")

    def __repr__(self):
        return f"<Voto envio={self.envio_id} votante={self.usuario_votante_id} aprueba={self.aprueba}>"


# ---------------------------------------------------------------------------
# PublicacionForo — foro simple por comunidad (texto + foto opcional)
# ---------------------------------------------------------------------------
class PublicacionForo(db.Model):
    __tablename__ = "publicacion_foro"

    id = db.Column(db.Integer, primary_key=True)
    comunidad_id = db.Column(db.Integer, db.ForeignKey("comunidad.id"), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"), nullable=False)
    texto = db.Column(db.Text, nullable=False, default="")
    # Igual que Envio.foto_url: guarda la ruta relativa servida por
    # dashboard.uploads. A diferencia de Envio, acá es opcional — una
    # publicación puede ser solo texto (ver api/foro.py: exige al menos
    # uno de los dos, texto o foto, no ambos vacíos).
    foto_url = db.Column(db.String(300), nullable=True)
    timestamp = db.Column(db.DateTime, nullable=False, default=ahora_utc, index=True)

    comunidad = db.relationship("Comunidad", back_populates="publicaciones_foro")
    usuario = db.relationship("Usuario", back_populates="publicaciones_foro")

    def __repr__(self):
        return f"<PublicacionForo {self.id} c={self.comunidad_id} u={self.usuario_id}>"


# ---------------------------------------------------------------------------
# Temporada
# ---------------------------------------------------------------------------
class Temporada(db.Model):
    __tablename__ = "temporada"

    id = db.Column(db.Integer, primary_key=True)
    comunidad_id = db.Column(db.Integer, db.ForeignKey("comunidad.id"), nullable=False)
    fecha_inicio = db.Column(db.DateTime, nullable=False, default=ahora_utc)
    fecha_fin = db.Column(db.DateTime, nullable=False)
    # activa|cerrando|cerrada — "cerrando" es un estado transitorio
    # mientras el cierre corre en un hilo de background (ver
    # api/comunidades.cerrar_temporada), para que dos clics seguidos en
    # "Cerrar temporada" no disparen el cierre dos veces.
    estado = db.Column(db.String(10), nullable=False, default="activa")

    comunidad = db.relationship("Comunidad", back_populates="temporadas")
    resultados = db.relationship("ResultadoTemporada", back_populates="temporada", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Temporada {self.id} c={self.comunidad_id} {self.estado}>"


# ---------------------------------------------------------------------------
# ResultadoTemporada  (historial permanente — nunca se borra)
# ---------------------------------------------------------------------------
class ResultadoTemporada(db.Model):
    __tablename__ = "resultado_temporada"

    id = db.Column(db.Integer, primary_key=True)
    temporada_id = db.Column(db.Integer, db.ForeignKey("temporada.id"), nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuario.id"), nullable=False)
    puntos_finales = db.Column(db.Integer, nullable=False, default=0)
    posicion = db.Column(db.Integer, nullable=False)
    recompensa_otorgada = db.Column(db.String(20), nullable=True)  # oro|plata|bronce|None

    temporada = db.relationship("Temporada", back_populates="resultados")
    usuario = db.relationship("Usuario", back_populates="resultados")

    def __repr__(self):
        return f"<Resultado t={self.temporada_id} u={self.usuario_id} pos={self.posicion}>"
