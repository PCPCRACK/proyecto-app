"""
dashboard/ — blueprint que sirve el frontend HTML+Jinja del MVP:
la página de inicio ("/") y los archivos de evidencia subidos
(/uploads/<filename>).

Las plantillas (dashboard/templates/) y estáticos (dashboard/static/)
son propios de este blueprint; register_blueprints() en api/__init__.py
no toca este módulo, se registra aparte desde app.py porque conceptualmente
es la capa de presentación, no la API de dominio.
"""
from flask import Blueprint, render_template, send_from_directory, current_app, redirect, url_for
from flask_login import current_user

dashboard_bp = Blueprint(
    "dashboard", __name__, template_folder="templates", static_folder="static"
)


@dashboard_bp.route("/")
def home():
    if current_user.is_authenticated:
        return redirect(url_for("comunidades.index"))
    return render_template("landing.html")


@dashboard_bp.route("/uploads/<path:filename>")
def uploads(filename):
    return send_from_directory(current_app.config["UPLOAD_FOLDER"], filename)
