"""Create a demo project and sub-project with Python roost under $HOME, then print how Python reads them."""
import json
from roost.core import config, projectdata

config.projects_dir().mkdir(parents=True, exist_ok=True)
top = projectdata.create_project("demo-launch", "Café rollout: phase one", label="Demo Launch")
projectdata.set_status(top, "active")
sub = projectdata.create_subproject("demo-launch/badge-printers", "feature", "Swap the badge printers")
projectdata.set_status(sub, "in review")
p = projectdata.read_project(top)
s = projectdata.read_subprojects(top)[0]
print(json.dumps({
    "project": {"id": p["id"], "label": p["label"], "description": p["summary"], "status": p["status"], "type": p["type"]},
    "sub": {"id": s["id"], "label": s["title"], "description": s["summary"], "status": s["status"], "type": s["type"]},
}, ensure_ascii=False))
