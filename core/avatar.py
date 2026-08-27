"""
core/avatar.py
================
Catálogo canónico del avatar por capas (reemplaza el placeholder viejo
de color + ícono). Vive en core/ porque es una regla de dominio válida
tanto para el registro de un usuario nuevo como para el endpoint de
edición (api/perfil.py) — no depende de Flask ni de cómo se expone
hacia afuera.

Cómo agregar algo nuevo sin rediseñar el sistema:
- Una opción nueva dentro de una categoría existente (ej. un pelo_estilo
  "mohawk"): agregarla a la lista de esa categoría acá abajo. Nada más
  cambia — ni el modelo, ni la validación, ni los avatares ya guardados
  (que simplemente no la usan hasta que alguien la elija).
- Una categoría nueva entera (ej. "sombrero", "fondo"): agregar una
  entrada nueva a CATEGORIAS_AVATAR y a AVATAR_POR_DEFECTO. Los
  avatares guardados antes de que existiera esa categoría simplemente
  no la tienen — avatar_config_valida() no exige que estén todas las
  categorías presentes, y el front usa el valor por defecto para las
  que falten (ver retos-app-movil/avatar/catalogo.ts, mismo patrón del
  lado del cliente).
- Nunca reordenar ni reusar la clave de una opción ya publicada: los
  avatares guardados la referencian por ese string exacto.

El mismo catálogo (categorías + opciones) está espejado a mano en
retos-app-movil/avatar/catalogo.ts, que es quien de verdad dibuja el
avatar (acá solo se usa para el valor por defecto de un usuario nuevo
y para validar lo que llega en PATCH /perfil/avatar). Mantenerlos en
sync si se agrega/saca una opción.
"""
CATEGORIAS_AVATAR: dict[str, list[str]] = {
    "cara": ["ovalada", "redonda", "cuadrada"],
    "piel": ["muy_clara", "clara", "media", "oscura", "muy_oscura"],
    "ojos": ["redondos", "rasgados"],
    "pelo_estilo": ["corto", "largo", "rulos", "calvo"],
    "pelo_color": ["negro", "castano", "rubio", "gris"],
    "ropa_estilo": ["camiseta", "hoodie"],
    "ropa_color": ["azul", "rojo", "verde", "amarillo", "morado", "negro"],
    "accesorio": ["ninguno", "lentes", "gorra"],
}

AVATAR_POR_DEFECTO: dict[str, str] = {
    "cara": "ovalada",
    "piel": "media",
    "ojos": "redondos",
    "pelo_estilo": "corto",
    "pelo_color": "negro",
    "ropa_estilo": "camiseta",
    "ropa_color": "azul",
    "accesorio": "ninguno",
}


def avatar_config_valida(config: dict) -> bool:
    """True si `config` es un dict cuyas claves son categorías
    conocidas y cuyos valores son opciones válidas de esa categoría.
    No exige que estén TODAS las categorías (una config parcial es
    válida — el front rellena lo que falte con el default), pero sí
    que lo que esté, esté bien: una categoría desconocida o un valor
    que no existe en esa categoría invalida todo el dict."""
    if not isinstance(config, dict):
        return False
    for categoria, valor in config.items():
        opciones = CATEGORIAS_AVATAR.get(categoria)
        if opciones is None or valor not in opciones:
            return False
    return True


def fusionar_avatar_config(actual: dict, cambios: dict) -> dict:
    """Combina la config guardada con los cambios de un PATCH parcial:
    default < actual < cambios (los cambios ganan). Si `actual` está
    en el formato viejo ({"color":..,"icono":..}) o es basura, se
    ignora en vez de mezclarse con el catálogo nuevo — el resultado de
    cualquier PATCH exitoso queda siempre en formato nuevo y completo
    (las 8 categorías presentes), así el cliente no tiene que lidiar
    con configs a medio migrar una vez que el usuario tocó el editor."""
    base = actual if avatar_config_valida(actual) else {}
    return {**AVATAR_POR_DEFECTO, **base, **cambios}
