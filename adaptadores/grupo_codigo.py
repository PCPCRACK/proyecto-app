"""
adaptadores/grupo_codigo.py
=============================
Primera implementación concreta de ComunidadAdapterBase: comunidad
"privada" a la que se entra con un código de invitación alfanumérico
(típico grupo de amigos/familia/compañeros).
"""
import random
import string

from core.modelo_eventos import Comunidad

from adaptadores.base import ComunidadAdapterBase

LONGITUD_CODIGO = 6
ALFABETO = string.ascii_uppercase + string.digits


class GrupoCodigoAdapter(ComunidadAdapterBase):
    tipo = "grupo_codigo"

    def generar_credencial_acceso(self, **kwargs) -> str:
        """Código aleatorio de 6 caracteres (mayúsculas + dígitos),
        único entre todas las comunidades existentes."""
        while True:
            codigo = "".join(random.choices(ALFABETO, k=LONGITUD_CODIGO))
            existe = Comunidad.query.filter_by(codigo_invitacion=codigo).first()
            if not existe:
                return codigo

    def validar_credencial(self, comunidad: Comunidad, credencial_aportada: str) -> bool:
        if not credencial_aportada:
            return False
        return credencial_aportada.strip().upper() == comunidad.codigo_invitacion.upper()
