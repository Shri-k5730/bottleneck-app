import yaml, os
from pathlib import Path

NAMES_PATH = (Path(__file__).parents[3] / "config" / "names.yaml").resolve()

_cache = None
def _load():
    global _cache
    if _cache is None:
        try:
            with open(NAMES_PATH, "r", encoding="utf-8") as f:
                _cache = yaml.safe_load(f) or {}
        except Exception:
            _cache = {}
    return _cache

def line_display(line_id: str) -> str:
    m = _load()
    # Prefer a global line_name in the file; else fall back to id
    return m.get("line_name") or line_id

def station_display(station_id: str) -> str:
    m = _load().get("stations", {})
    return m.get(station_id, station_id)

def buffer_display(buffer_id: str) -> str:
    m = _load().get("buffers", {})
    return m.get(buffer_id, buffer_id)

def zone_of_station(station_id: str) -> str:
    m = _load().get("zones", {})
    return m.get(station_id, "")
