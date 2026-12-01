from pathlib import Path

from fastapi.templating import Jinja2Templates

DASHBOARD = Path(__file__).resolve().parents[2] / "dashboard"
templates = Jinja2Templates(directory=DASHBOARD / "templates")
