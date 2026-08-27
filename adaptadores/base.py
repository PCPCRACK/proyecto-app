"""
adaptadores/base.py
=====================
Interfaz abstracta que TODO "tipo de comunidad" debe cumplir.

La idea de arquitectura: el core (modelo, motor de puntos, temporadas)
no sabe nada sobre "cómo se entra a una comunidad" — eso es un detalle
de cada tipo. Hoy solo existe un tipo (grupo por código de invitación,
en grupo_codigo.py), pero el mismo patrón debe soportar mañana, sin
tocar el core:
  - comunidad de barrio (validación por proximidad GPS)
  - comunidad de empresa (validación por dominio de correo)
  - etc.

Cada adaptador es responsable de dos cosas y nada más:
  1. Cómo se genera la "credencial de acceso" de una comunidad nueva
     (un código de invitación, una geocerca, un dominio de correo...).
  2. Cómo se valida que un usuario puede unirse dado algo que aportó
     (el código que escribió, su ubicación, su email...).

Todo lo demás (crear tipos de reto, votar, rankear, cerrar temporada)
es igual sin importar el tipo de comunidad y vive en core/.
"""
from abc import ABC, abstractmethod

from core.modelo_eventos import Comunidad, MembresiaComunidad, Usuario


class CredencialInvalidaError(Exception):
    """La credencial de acceso aportada por el usuario no es válida
    para unirse a esta comunidad (código incorrecto, fuera de la zona
    GPS, dominio de correo no autorizado, etc.)."""


class ComunidadAdapterBase(ABC):
    """Contrato que debe implementar cada tipo de comunidad."""

    #: Identificador corto y estable, igual al valor guardado en
    #: Comunidad.tipo (ej. "grupo_codigo"). Debe ser único entre adaptadores.
    tipo: str = ""

    @abstractmethod
    def generar_credencial_acceso(self, **kwargs) -> str:
        """Genera el dato que se guardará en Comunidad.codigo_invitacion
        y que los nuevos miembros usarán para pedir unirse. Para
        'grupo_codigo' es un código alfanumérico aleatorio; para un
        futuro tipo 'barrio' podría ser, por ejemplo, un identificador
        de geocerca."""
        raise NotImplementedError

    @abstractmethod
    def validar_credencial(self, comunidad: Comunidad, credencial_aportada: str) -> bool:
        """Devuelve True si `credencial_aportada` (lo que el usuario
        escribió/aportó al intentar unirse) es válida para esta
        comunidad."""
        raise NotImplementedError

    def datos_extra_membresia(self, **kwargs) -> dict:
        """Hook opcional: datos propios del adaptador que hay que guardar
        en la membresía al unirse (ej. la dirección autodeclarada en
        'zona_geografica' — ver adaptadores/zona_geografica.py). Se
        guardan en MembresiaComunidad.datos_extra_json y NUNCA se
        muestran a otros miembros, solo sirven para uso interno del
        propio adaptador (verificación, futuras insignias, etc.).
        Por defecto no hay datos extra que guardar. Este es también el
        punto pensado para que a futuro un adaptador agregue una
        verificación adicional (ej. GPS) sin tener que tocar el resto
        del sistema ni la firma de unirse()."""
        return {}

    def crear_comunidad(self, nombre: str, creador: Usuario, **kwargs) -> Comunidad:
        """Crea la comunidad, genera su credencial de acceso y agrega al
        creador como admin. El comportamiento es común a todos los
        adaptadores; normalmente NO hace falta sobreescribir este
        método, solo generar_credencial_acceso()."""
        from extensions import db
        from core.temporadas import crear_temporada

        comunidad = Comunidad(
            nombre=nombre,
            tipo=self.tipo,
            codigo_invitacion=self.generar_credencial_acceso(**kwargs),
        )
        db.session.add(comunidad)
        db.session.flush()  # asigna comunidad.id sin cerrar la transacción

        membresia = MembresiaComunidad(usuario_id=creador.id, comunidad_id=comunidad.id, rol="admin")
        db.session.add(membresia)
        db.session.commit()

        # Toda comunidad nace con su primera temporada activa.
        crear_temporada(comunidad.id)

        return comunidad

    def unirse(self, comunidad: Comunidad, usuario: Usuario, credencial_aportada: str, **datos_join) -> MembresiaComunidad:
        """Valida la credencial y crea la membresía. Comportamiento común
        a todos los adaptadores; normalmente NO hace falta sobreescribirlo.
        `**datos_join` son datos adicionales específicos del adaptador
        (ej. `direccion=...` en zona_geografica) que se pasan tal cual a
        datos_extra_membresia()."""
        from extensions import db

        ya_es_miembro = MembresiaComunidad.query.filter_by(
            usuario_id=usuario.id, comunidad_id=comunidad.id
        ).first()
        if ya_es_miembro:
            return ya_es_miembro

        if not self.validar_credencial(comunidad, credencial_aportada):
            raise CredencialInvalidaError("La credencial de acceso no es válida para esta comunidad.")

        membresia = MembresiaComunidad(
            usuario_id=usuario.id,
            comunidad_id=comunidad.id,
            rol="miembro",
            datos_extra_json=self.datos_extra_membresia(credencial_aportada=credencial_aportada, **datos_join),
        )
        db.session.add(membresia)
        db.session.commit()
        return membresia
