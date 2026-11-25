"""
core/verificadores/health_connect.py
=======================================
Primera implementación concreta de VerificadorSaludBase: datos leídos
del lado del cliente (app móvil, Android) desde Health Connect. El
backend nunca habla con Health Connect directamente — no tiene forma
de hacerlo, es una API on-device — así que "verificar" acá es
simplemente aplicar la regla genérica de la base (métrica correcta +
valor >= objetivo) sobre el dato que la app ya leyó y mandó. La
confianza en que el dato es real depende de que Health Connect exige
permiso explícito del usuario para leer sus propios datos de salud; lo
que el backend puede controlar (y controla) es la fuente declarada
(queda auditada en Envio.fuente_verificacion) y el límite anti-abuso
de 1 envío por reto cada 24h, igual que con evidencia por foto.
"""
from core.verificadores.base import VerificadorSaludBase


class VerificadorHealthConnect(VerificadorSaludBase):
    fuente = "health_connect"

    def metricas_soportadas(self) -> tuple[str, ...]:
        return ("pasos", "distancia_km", "calorias")
