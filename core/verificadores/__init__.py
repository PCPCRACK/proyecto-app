"""
Registro de verificadores de salud disponibles. Mismo patrón que
adaptadores/__init__.py: cada "fuente" (Envio.fuente_verificacion) se
resuelve acá a su implementación concreta. Agregar una fuente nueva
(Apple HealthKit, Strava...) es crear una clase en su propio módulo
que herede de VerificadorSaludBase e inscribirla en este diccionario —
core/motor_puntos.py y api/envios.py no necesitan cambiar.
"""
from core.verificadores.health_connect import VerificadorHealthConnect

VERIFICADORES = {
    VerificadorHealthConnect.fuente: VerificadorHealthConnect(),
}


def obtener_verificador(fuente: str):
    try:
        return VERIFICADORES[fuente]
    except KeyError:
        raise ValueError(f"Fuente de verificación no soportada: '{fuente}'")
