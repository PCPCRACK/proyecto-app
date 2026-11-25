"""
core/verificadores/base.py
=============================
Interfaz abstracta que todo "método de verificación automática" de un
TipoReto debe cumplir. Mismo patrón que adaptadores/base.py (tipos de
COMUNIDAD) pero para un problema distinto: ese paquete decide "cómo se
entra a una comunidad", este decide "cómo se aprueba un reto sin pasar
por evidencia+votación".

Por qué un paquete aparte y no meterlo en adaptadores/: adaptadores/
ya tiene un contrato específico (generar_credencial_acceso,
validar_credencial, unirse a una comunidad) que no tiene nada que ver
con verificar una métrica de salud contra un umbral — forzarlo ahí
mezclaría dos conceptos de dominio distintos. El nombre del paquete
("verificadores") queda genérico a propósito para que mañana quepan
otras fuentes (Apple HealthKit, Strava, lo que sea) sin rediseñar nada,
igual que adaptadores/ ya soporta tipos de comunidad nuevos.

Hoy solo existe un verificador (health_connect.py). Agregar uno nuevo
es: una clase que herede de VerificadorSaludBase, declarar qué
métricas soporta, y registrarla en core/verificadores/__init__.py —
nada en core/motor_puntos.py ni en api/ necesita cambiar.
"""
from abc import ABC, abstractmethod


class VerificacionSaludError(Exception):
    """La lectura de salud aportada no alcanza para aprobar el reto
    automáticamente: métrica que no corresponde al reto, métrica que
    esta fuente no sabe reportar, o valor por debajo del objetivo."""


#: Catálogo de métricas que CUALQUIER verificador puede llegar a
#: reportar (independiente de la fuente). api/retos.py valida contra
#: esto al crear un reto "alto", antes incluso de saber qué fuente lo
#: va a verificar más adelante. Cada verificador declara en
#: metricas_soportadas() cuál subconjunto de esto sabe manejar.
METRICAS_CONOCIDAS = ("pasos", "distancia_km", "calorias")


class VerificadorSaludBase(ABC):
    """Contrato que debe implementar cada fuente de datos de salud."""

    #: Identificador corto y estable, igual al valor que se guarda en
    #: Envio.fuente_verificacion (ej. "health_connect"). Único entre
    #: verificadores.
    fuente: str = ""

    @abstractmethod
    def metricas_soportadas(self) -> tuple[str, ...]:
        """Subconjunto de METRICAS_CONOCIDAS que esta fuente sabe
        reportar. Ej. Health Connect hoy reporta pasos/distancia/
        calorías; una integración con un pulsómetro podría sumar
        "frecuencia_cardiaca" el día que exista esa métrica."""
        raise NotImplementedError

    def verificar(self, tipo_reto, metrica: str, valor: float) -> None:
        """No devuelve nada: si la lectura no alcanza, levanta
        VerificacionSaludError con un mensaje claro (lo atrapa la capa
        HTTP igual que ReglaNegocioError). Si no levanta nada, la
        lectura es válida y quien llama puede crear el Envio aprobado.

        La comparación (métrica correcta + valor >= objetivo) es
        genérica y vive acá en la base porque es igual sin importar la
        fuente — lo único que cambia entre fuentes es qué métricas son
        capaces de reportar (metricas_soportadas)."""
        if metrica not in self.metricas_soportadas():
            raise VerificacionSaludError(
                f"'{self.fuente}' no puede reportar la métrica '{metrica}'."
            )
        if tipo_reto.metrica_requerida != metrica:
            raise VerificacionSaludError(
                f"Este reto pide '{tipo_reto.metrica_requerida}', no '{metrica}'."
            )
        if valor < tipo_reto.valor_objetivo:
            raise VerificacionSaludError(
                f"No alcanza: el reto pide {tipo_reto.valor_objetivo} de "
                f"{tipo_reto.metrica_requerida} y se reportaron {valor}."
            )
