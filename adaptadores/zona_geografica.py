"""
adaptadores/zona_geografica.py
=================================
Segunda implementación de ComunidadAdapterBase: una comunidad ligada a
una zona geográfica (un barrio, una urbanización, un campus — el
nombre "zona_geografica" es genérico a propósito, no se asume que
siempre es un barrio residencial tradicional), verificada por código
postal autodeclarado.

Por qué código postal y no GPS: se investigó y no existe un dato
confiable y gratuito de límites de barrio en ningún proveedor (ni
siquiera Google Maps); el código postal en cambio sí es un dato
oficial estandarizado, así que es lo que se usa para verificar que
alguien "pertenece" a la zona en este MVP. No hay GPS todavía.

Flujo:
- Al crear la comunidad, el admin define el código postal que
  representa la zona. Se guarda en Comunidad.codigo_invitacion, el
  mismo campo que usa grupo_codigo — el nombre de columna sigue
  teniendo sentido, es "la credencial que hay que aportar para
  entrar", solo que acá no es aleatoria sino elegida por el admin.
- Para unirse, el usuario escribe su dirección completa y su código
  postal. Si el código postal coincide con el de la comunidad, se le
  permite unirse.
- La dirección se guarda (MembresiaComunidad.datos_extra_json) solo
  para uso interno de verificación — nunca se muestra a otros
  miembros ni en ninguna plantilla; lo único visible de un miembro
  para el resto de la comunidad sigue siendo nombre + avatar, igual
  que en grupo_codigo.

Punto de extensión a futuro (sin bloquear este MVP): una verificación
GPS adicional — por ejemplo una insignia de "vecino verificado" para
quien confirme su ubicación real al menos una vez — se agregaría como
otro dato en datos_extra_membresia() (ej. {"verificado_gps": True})
sin tocar el resto del sistema; ese hook ya está pensado para esto en
ComunidadAdapterBase.
"""
import re

from core.modelo_eventos import Comunidad

from adaptadores.base import ComunidadAdapterBase

# Genérico a propósito (no asumimos país): solo dígitos, 3 a 10
# caracteres cubre la gran mayoría de formatos de código postal.
PATRON_CODIGO_POSTAL = re.compile(r"^\d{3,10}$")


class ZonaGeograficaAdapter(ComunidadAdapterBase):
    tipo = "zona_geografica"

    def generar_credencial_acceso(self, codigo_postal: str = "", **kwargs) -> str:
        """A diferencia de grupo_codigo, acá la credencial no es
        aleatoria: la elige el admin al crear la comunidad (es el
        código postal de la zona que representa)."""
        codigo_postal = (codigo_postal or "").strip()
        if not PATRON_CODIGO_POSTAL.match(codigo_postal):
            raise ValueError("El código postal debe tener solo números (entre 3 y 10 dígitos).")
        if Comunidad.query.filter_by(codigo_invitacion=codigo_postal).first():
            raise ValueError("Ya existe una comunidad registrada con ese código postal.")
        return codigo_postal

    def validar_credencial(self, comunidad: Comunidad, credencial_aportada: str) -> bool:
        if not credencial_aportada:
            return False
        return credencial_aportada.strip() == comunidad.codigo_invitacion

    def datos_extra_membresia(self, direccion: str = "", **kwargs) -> dict:
        direccion = (direccion or "").strip()
        return {"direccion": direccion} if direccion else {}
