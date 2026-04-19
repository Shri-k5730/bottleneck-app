from fastapi import APIRouter, Depends
from pydantic import BaseModel
from infra.auth import dev_auth_dependency
from infra.names import _load, line_display, station_display, buffer_display

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])

class NamesOut(BaseModel):
    line_id: str
    line_name: str | None = None
    station_map: dict[str, str] = {}
    buffer_map: dict[str, str] = {}

@router.get("/names", response_model=NamesOut)
def names():
    raw = _load() or {}
    stations = raw.get("stations", {})
    buffers = raw.get("buffers", {})
    line_id = raw.get("line_id", "LINE_A")
    return {
        "line_id": line_id,
        "line_name": raw.get("line_name"),
        "station_map": stations,
        "buffer_map": buffers
    }
