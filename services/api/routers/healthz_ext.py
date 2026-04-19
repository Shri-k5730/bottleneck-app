from fastapi import APIRouter, Depends
from infra.storage import load_recent_events, load_recent_cycles, load_recent_buffers
from infra.auth import dev_auth_dependency

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])

@router.get("/deep")
def deep_health(line_id: str = "LINE_A"):
    ev = not load_recent_events(line_id).empty
    cy = not load_recent_cycles(line_id).empty
    bu = not load_recent_buffers(line_id).empty
    status = "ok" if (ev and cy and bu) else "degraded"
    return {"status": status, "events": ev, "cycles": cy, "buffers": bu}
