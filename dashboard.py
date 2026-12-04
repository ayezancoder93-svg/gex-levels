"""Write dashboard.html from the latest levels:  py dashboard.py   (open the file in any browser, no internet needed)"""
import json
from pathlib import Path

HERE = Path(__file__).parent
src = sorted((HERE / "data").glob("levels_*.json"))[-1]
lines = json.loads(src.read_text(encoding="utf-8"))["lines"]
page = (HERE / "dashboard_template.html").read_text(encoding="utf-8").replace("/*@DATA@*/{}", json.dumps(lines).replace("<", "\u003c"))
(HERE / "dashboard.html").write_text(page, encoding="utf-8")
print("dashboard.html written from", src.name)
