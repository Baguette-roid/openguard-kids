from pathlib import Path

from fastapi.templating import Jinja2Templates

from .labels import app_name

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
templates = Jinja2Templates(directory=DASHBOARD / "templates")
templates.env.filters["app"] = app_name
