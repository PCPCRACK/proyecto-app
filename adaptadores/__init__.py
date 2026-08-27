"""
Registro de adaptadores de comunidad disponibles.

Cada "tipo" de comunidad (columna Comunidad.tipo) se resuelve aquí a su
implementación concreta. Para agregar un tipo nuevo en el futuro
(barrio por GPS, empresa por dominio de correo, etc.) basta con crear
una clase que herede de ComunidadAdapterBase e inscribirla en este
diccionario — el resto del sistema (api/, dashboard/) no necesita
cambiar porque siempre programa contra la interfaz abstracta.
"""
from adaptadores.grupo_codigo import GrupoCodigoAdapter
from adaptadores.zona_geografica import ZonaGeograficaAdapter

ADAPTADORES = {
    GrupoCodigoAdapter.tipo: GrupoCodigoAdapter(),
    ZonaGeograficaAdapter.tipo: ZonaGeograficaAdapter(),
}


def obtener_adaptador(tipo: str):
    try:
        return ADAPTADORES[tipo]
    except KeyError:
        raise ValueError(f"Tipo de comunidad no soportado: '{tipo}'")
