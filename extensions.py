"""
Instancias compartidas de extensiones Flask.

Se definen aquí (fuera de app.py) para evitar imports circulares: tanto
core/, adaptadores/, api/ como app.py importan `db` y `login_manager`
desde este módulo sin depender unos de otros.

`jwt` autentica la API (api/) — ver api/auth_utils.py. `login_manager`
sigue existiendo solo para que `current_user` no rompa las plantillas
de dashboard/ (que quedaron con su login por sesión, sin tocar); no
hay ninguna vista de api/ que ya dependa de `login_manager`.
"""
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager
from flask_jwt_extended import JWTManager

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = "auth.login"
login_manager.login_message = "Inicia sesión para continuar."
login_manager.login_message_category = "info"

jwt = JWTManager()
