import os, glob, json
from pathlib import Path
import pandas as pd
import numpy as np
from joblib import load

from infra.storage import load_recent_events, load_recent_cycles, load_recent_buffers
from domain.bottleneck import bottleneck_now

MODELS_DIR = Path(__file__).resolve().parents[1] / "models"
MODEL_PATH = MODELS_DIR / "bottleneck_rf.pkl"
META_PATH  = MODELS_DIR / "bottleneck_meta.json"

def _minute(df: pd.DataFrame, ts_col="ts_utc"):
    if df.empty: return df
    out = df.copy()
    out[ts_col] = pd.to_datetime(out[ts_col], utc=True, errors="coerce")
    out = out.dropna(subset=[ts_col])
    out["minute"] = out[ts_col].dt.floor("min")
    return out

def latest_feature_row(line_id: str) -> tuple[pd.DataFrame, str, dict]:
    ev = _minute(load_recent_events(line_id))
    cy = _minute(load_recent_cycles(line_id))
    bu = _minute(load_recent_buffers(line_id))

    if ev.empty or cy.empty:
        return pd.DataFrame(), "", {"bottleneck": None}

    common = sorted(set(ev["minute"]) & set(cy["minute"]))
    if not common:
        return pd.DataFrame(), "", {"bottleneck": None}
    m = common[-1]
    ev_m = ev[ev["minute"] == m]
    cy_m = cy[cy["minute"] == m]
    bu_m = bu[bu["minute"] == m] if not bu.empty else pd.DataFrame()

    det_label, _ = bottleneck_now(cy_m, ev_m)

    f = {}
    for sid, g in cy_m.groupby("station_id"):
        f[f"ct_{sid}"] = float(g["ct_ms"].mean())

    f["run_ratio"] = float((ev_m["state"] == "RUN").mean()) if not ev_m.empty else 0.0

    if not bu_m.empty:
        f["buf_blocked"] = float(bu_m["blocked_ratio"].mean())
        f["buf_starved"] = float(bu_m["starved_ratio"].mean())
        fill = (bu_m["current_qty"] / bu_m["capacity_qty"]).replace([np.inf,-np.inf], np.nan).fillna(0).clip(0,1).mean()
        f["buf_fill"] = float(fill)
    else:
        f["buf_blocked"] = 0.0
        f["buf_starved"] = 0.0
        f["buf_fill"] = 0.0

    meta = json.loads(META_PATH.read_text(encoding="utf-8")) if META_PATH.exists() else {"features": sorted(f.keys())}
    cols = meta.get("features", sorted(f.keys()))
    row = {c: float(f.get(c, 0.0)) for c in cols}
    X = pd.DataFrame([row], columns=cols)
    return X, pd.to_datetime(m).isoformat(), {"bottleneck": det_label}

def load_model():
    if not MODEL_PATH.exists():
        return None
    blob = load(MODEL_PATH)
    model = blob["model"]
    features = blob["features"]
    classes = blob["classes"]
    return model, features, classes
