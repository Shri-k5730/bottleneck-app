import os, glob, pandas as pd
from pathlib import Path

# Resolve to absolute, even if caller runs from another CWD
_default = Path(__file__).parents[2] / "data" / "bronze"
BRONZE = os.environ.get("OBJECT_STORE_PATH", str(_default.resolve()))

def _read_latest(path: str, pattern: str) -> pd.DataFrame:
    base = Path(BRONZE) / path
    files = sorted(glob.glob(str(base / pattern)))
    if not files:
        return pd.DataFrame()
    try:
        return pd.read_parquet(files[-1])
    except Exception:
        return pd.DataFrame()  # fail-safe: never explode on bad parquet

def load_recent_events(line_id: str) -> pd.DataFrame:
    return _read_latest(f"{line_id}/station_events", "*.parquet")

def load_recent_cycles(line_id: str) -> pd.DataFrame:
    return _read_latest(f"{line_id}/cycle_time", "*.parquet")

def load_recent_buffers(line_id: str) -> pd.DataFrame:
    return _read_latest(f"{line_id}/buffers", "*.parquet")
