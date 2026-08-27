"""
tests/conftest.py
===================
Fixtures compartidos por todos los tests: una app Flask por test, con
BD SQLite en memoria y carpeta de uploads temporal (mismo patrón que
test_flujo_completo.py, pero reusable por pytest y aislado de
instance/retos.db). El cron de temporadas (APScheduler) no arranca
porque TESTING=True lo deshabilita (ver app.py).
"""
import tempfile

import pytest

from app import create_app
from config import Config


class ConfigPrueba(Config):
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    SECRET_KEY = "test-secret-key"
    UPLOAD_FOLDER = tempfile.mkdtemp()
    TESTING = True


@pytest.fixture()
def app():
    application = create_app(ConfigPrueba)
    application.testing = True
    yield application


@pytest.fixture()
def app_ctx(app):
    with app.app_context():
        yield app


@pytest.fixture()
def client(app):
    return app.test_client()
