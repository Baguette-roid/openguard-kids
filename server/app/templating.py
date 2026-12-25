from datetime import datetime
from pathlib import Path

from fastapi.templating import Jinja2Templates

from .config import TZ
from .labels import app_icon, app_name, sky_phase

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
templates = Jinja2Templates(directory=DASHBOARD / "templates")
templates.env.filters["app"] = app_name
templates.env.filters["app_icon"] = app_icon
templates.env.globals["sky"] = lambda: sky_phase(datetime.now(TZ).hour)
