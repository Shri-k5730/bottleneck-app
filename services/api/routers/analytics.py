from fastapi import APIRouter, Depends
from pydantic import BaseModel
import pandas as pd
import numpy as np
from typing import List, Dict, Any

from infra.auth import dev_auth_dependency
from infra.storage import load_recent_events, load_recent_cycles, load_recent_buffers
from infra.state import apply_overrides
from domain.opr import buffer_aware_opr
from domain.bottleneck import bottleneck_now
from infra.log import get_logger

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])
log = get_logger("analytics")

class AnalyticsOut(BaseModel):
    opr_minutes: List[str]
    opr_values: List[float]
    bn_minutes: List[str]
    bn_values: List[str]
    ct_by_station: Dict[str, float]
    buffer_snapshot: List[Dict[str, Any]]
    dcp_drift: Dict[str, float] = {}
    notes: List[str] | None = None


@router.get("/{line_id}/analytics", response_model=AnalyticsOut)
def analytics(line_id: str):
    notes: list[str] = []
    try:
        ev = load_recent_events(line_id)
        cy = load_recent_cycles(line_id)
        bu = load_recent_buffers(line_id)

        cy_eff, bu_eff, ov_notes = apply_overrides(line_id, cy, bu)
        if ov_notes:
            notes.append(f"overrides={ov_notes}")

        # Early exit if we have nothing
        if ev.empty:
            notes.append("no_events")
            return {
                "opr_minutes": [], "opr_values": [],
                "bn_minutes": [], "bn_values": [],
                "ct_by_station": {}, "buffer_snapshot": [],
                "notes": notes or None,
            }

        ev = ev.copy()
        ev["ts_utc"] = pd.to_datetime(ev["ts_utc"], utc=True, errors="coerce")
        ev = ev.dropna(subset=["ts_utc"]).sort_values("ts_utc")

        end = ev["ts_utc"].max().floor("min")
        minutes = [end - pd.Timedelta(minutes=i) for i in range(5, -1, -1)]

        opr_minutes, opr_values = [], []
        bn_minutes, bn_values = [], []

        for m in minutes:
            m_next = m + pd.Timedelta(minutes=1)
            ev_slice = ev[(ev["ts_utc"] >= m) & (ev["ts_utc"] < m_next)]
            if ev_slice.empty:
                opr_minutes.append(m.isoformat())
                opr_values.append(0.0)
                bn_minutes.append(m.isoformat())
                bn_values.append("")
                continue

            cy_slice = cy_eff[(cy_eff["ts_utc"] >= m - pd.Timedelta(minutes=5)) & (cy_eff["ts_utc"] < m_next)] if not cy_eff.empty else cy_eff
            bu_slice = bu_eff[(bu_eff["ts_utc"] >= m - pd.Timedelta(minutes=5)) & (bu_eff["ts_utc"] < m_next)] if not bu_eff.empty else bu_eff

            try:
                opr_val = float(buffer_aware_opr(ev_slice, bu_slice, window_s=60))
                if not np.isfinite(opr_val):
                    opr_val = 0.0
            except Exception as e:
                log.warning(f"OPR calc failed at {m}: {e}")
                opr_val = 0.0
            opr_minutes.append(m.isoformat())
            opr_values.append(opr_val)

            try:
                bn, _ = bottleneck_now(cy_slice, ev_slice) if not cy_slice.empty else (None, [])
            except Exception as e:
                log.warning(f"BN calc failed at {m}: {e}")
                bn = None
            bn_minutes.append(m.isoformat())
            bn_values.append(bn or "")

        # CT by station (recent window)
        ct_by_station = {}
        if not cy_eff.empty:
            cutoff = end - pd.Timedelta(minutes=5)
            cy_win = cy_eff[cy_eff["ts_utc"] >= cutoff]
            if not cy_win.empty:
                ct_by_station = (
                    cy_win.groupby("station_id")["ct_ms"]
                    .mean()
                    .replace([np.inf, -np.inf], np.nan)
                    .dropna()
                    .sort_values(ascending=False)
                    .astype(float)
                    .round(1)
                    .to_dict()
                )

        # Latest buffer snapshot
        buffer_snapshot = []
        if not bu_eff.empty:
            bu_latest = bu_eff.sort_values("ts_utc").groupby("buffer_id").tail(1)
            for _, r in bu_latest.iterrows():
                cap = int(r.get("capacity_qty") or 0)
                qty = int(r.get("current_qty") or 0)
                blocked = float(r.get("blocked_ratio") or 0.0)
                starved = float(r.get("starved_ratio") or 0.0)
                buffer_snapshot.append({
                    "buffer_id": r["buffer_id"],
                    "current_qty": qty,
                    "capacity_qty": cap,
                    "blocked_ratio": blocked,
                    "starved_ratio": starved,
                })

        # --- DCP drift score ---
        # Use last 30 min window
        if not ev.empty:
            ev30 = ev[ev["ts_utc"] >= ev["ts_utc"].max() - pd.Timedelta(minutes=30)]
        else:
            ev30 = pd.DataFrame(columns=["station_id","state","ts_utc","duration_s"])

        dcp_drift = {}

        if not ev30.empty:
            for sid, g in ev30.groupby("station_id"):
                # Number of FAULT events
                faults = (g["state"] == "FAULT").sum()

                # Short stops and dwell only if we have duration_s
                if "duration_s" in g.columns:
                    short = g[g["duration_s"] <= 5].shape[0]
                    dwell = g.loc[g["state"] == "FAULT", "duration_s"].sum()
                else:
                    short = 0
                    dwell = 0.0

                # Composite score: faults + short stops + scaled dwell
                score = faults * 1.0 + short * 0.5 + dwell / 10.0
                dcp_drift[sid] = round(score, 2)


        # -----------------------
        return {
            "opr_minutes": opr_minutes,
            "opr_values": opr_values,
            "bn_minutes": bn_minutes,
            "bn_values": bn_values,
            "ct_by_station": ct_by_station,
            "buffer_snapshot": buffer_snapshot,
            "dcp_drift": dcp_drift,
            "notes": notes or None,
        }


    except Exception as e:
        log.exception(f"analytics({line_id}) failed: {e}")
        return {
            "opr_minutes": [], "opr_values": [],
            "bn_minutes": [], "bn_values": [],
            "ct_by_station": {}, "buffer_snapshot": [],
            "notes": [f"internal_error: {type(e).__name__}"],
        }
