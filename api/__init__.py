"""
Registro central de blueprints. app.py solo llama a
register_blueprints(app); cada módulo de api/ es dueño de sus propias
rutas y no necesita ser tocado desde afuera al agregar uno nuevo.
"""


def register_blueprints(app):
    from api.auth import auth_bp
    from api.comunidades import comunidades_bp
    from api.retos import retos_bp
    from api.envios import envios_bp
    from api.perfil import perfil_bp
    from api.foro import foro_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(comunidades_bp)
    app.register_blueprint(retos_bp)
    app.register_blueprint(envios_bp)
    app.register_blueprint(perfil_bp)
    app.register_blueprint(foro_bp)
