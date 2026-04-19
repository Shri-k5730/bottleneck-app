from fastapi import APIRouter, Depends
from pydantic import BaseModel
from typing import Any, Dict, List, Optional
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from infra.auth import dev_auth_dependency
from infra.storage import load_recent_events, load_recent_cycles, load_recent_buffers
from infra.names import line_display, station_display, buffer_display
from domain.bottleneck import bottleneck_now
from domain.opr import buffer_aware_opr
from infra.log import get_logger

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])
log = get_logger("nl_explain")


class ExplainIn(BaseModel):
    line_id: str
    k_minutes: int = 6
    require_llm: bool = False  # kept for compatibility, but we use deterministic fallback


class ExplainOut(BaseModel):
    summary: str
    mode: str  # "fallback" (no LLM) or "llm" in future
    facts: Dict[str, Any]
    actions: List[Dict[str, Any]] = []


def _minute_floor(dt: pd.Series) -> pd.Series:
    return pd.to_datetime(dt, utc=True, errors="coerce").dt.floor("min")


def _compute_dcp_drift(ev: pd.DataFrame) -> Dict[str, float]:
    """
    Compute a simple DCP drift / instability score per station using the
    last 30 minutes of station_events. Works even if duration_s is not present.
    """
    if ev.empty:
        return {}

    ev = ev.copy()
    ev["ts_utc"] = pd.to_datetime(ev["ts_utc"], utc=True, errors="coerce")
    ev = ev.dropna(subset=["ts_utc"])

    cutoff = ev["ts_utc"].max() - pd.Timedelta(minutes=30)
    ev30 = ev[ev["ts_utc"] >= cutoff]
    if ev30.empty:
        return {}

    drift: Dict[str, float] = {}
    for sid, g in ev30.groupby("station_id"):
        faults = (g["state"] == "FAULT").sum()

        if "duration_s" in g.columns:
            short = g[g["duration_s"] <= 5].shape[0]
            dwell = g.loc[g["state"] == "FAULT", "duration_s"].sum()
        else:
            short = 0
            dwell = 0.0

        score = faults * 1.0 + short * 0.5 + dwell / 10.0
        drift[sid] = round(float(score), 2)

    return drift


def _latest_buffers(bu: pd.DataFrame) -> List[Dict[str, Any]]:
    if bu.empty:
        return []
    bu = bu.copy()
    bu["ts_utc"] = pd.to_datetime(bu["ts_utc"], utc=True, errors="coerce")
    bu = bu.dropna(subset=["ts_utc"])
    latest = bu.sort_values("ts_utc").groupby("buffer_id").tail(1)

    out: List[Dict[str, Any]] = []
    for _, r in latest.iterrows():
        cap = int(r.get("capacity_qty") or 0)
        qty = int(r.get("current_qty") or 0)
        fill = float(qty) / cap if cap > 0 else 0.0
        out.append(
            {
                "buffer_id": r["buffer_id"],
                "buffer_name": buffer_display(r["buffer_id"]),
                "current_qty": qty,
                "capacity_qty": cap,
                "fill_ratio": round(float(fill), 2),
                "blocked_ratio": float(r.get("blocked_ratio") or 0.0),
                "starved_ratio": float(r.get("starved_ratio") or 0.0),
            }
        )
    return out


def _build_facts(line_id: str, k_minutes: int) -> Dict[str, Any]:
    ev = load_recent_events(line_id)
    cy = load_recent_cycles(line_id)
    bu = load_recent_buffers(line_id)

    if ev.empty:
        return {
            "line_id": line_id,
            "line_name": line_display(line_id),
            "window_minutes": k_minutes,
            "takt_compliance": 0.0,
            "bottleneck_station_id": None,
            "bottleneck_station_name": None,
            "next_at_risk_ids": [],
            "next_at_risk_names": [],
            "dcp_drift": {},
            "buffers": [],
            "has_data": False,
        }

    ev = ev.copy()
    ev["ts_utc"] = pd.to_datetime(ev["ts_utc"], utc=True, errors="coerce")
    ev = ev.dropna(subset=["ts_utc"]).sort_values("ts_utc")

    end = ev["ts_utc"].max()
    start = end - pd.Timedelta(minutes=k_minutes)

    ev_win = ev[(ev["ts_utc"] >= start) & (ev["ts_utc"] <= end)]
    if cy.empty:
        cy_win = cy
    else:
        cy = cy.copy()
        cy["ts_utc"] = pd.to_datetime(cy["ts_utc"], utc=True, errors="coerce")
        cy = cy.dropna(subset=["ts_utc"])
        cy_win = cy[(cy["ts_utc"] >= start) & (cy["ts_utc"] <= end)]

    if bu.empty:
        bu_win = bu
    else:
        bu = bu.copy()
        bu["ts_utc"] = pd.to_datetime(bu["ts_utc"], utc=True, errors="coerce")
        bu = bu.dropna(subset=["ts_utc"])
        bu_win = bu[(bu["ts_utc"] >= start) & (bu["ts_utc"] <= end)]

    # TAKT / OPR over the window
    try:
        takt = float(buffer_aware_opr(ev_win, bu_win, window_s=k_minutes * 60))
        if not np.isfinite(takt):
            takt = 0.0
    except Exception as e:
        log.warning(f"buffer_aware_opr failed in explain for {line_id}: {e}")
        takt = 0.0

    # Bottleneck and suspects in the window
    if cy_win.empty or ev_win.empty:
        bn_id, top3 = None, []
    else:
        try:
            bn_id, top3 = bottleneck_now(cy_win, ev_win)
            top3 = top3 or []
        except Exception as e:
            log.warning(f"bottleneck_now failed in explain for {line_id}: {e}")
            bn_id, top3 = None, []

    # DCP drift (last 30 min on full event stream)
    dcp_drift = _compute_dcp_drift(ev)

    # Buffers snapshot
    buffers_info = _latest_buffers(bu_win if not bu_win.empty else bu)

    line_name = line_display(line_id)
    bn_name = station_display(bn_id) if bn_id else None
    next_ids = [s for s in top3 if s != bn_id]
    next_names = [station_display(s) for s in next_ids]

    facts: Dict[str, Any] = {
        "line_id": line_id,
        "line_name": line_name,
        "window_minutes": k_minutes,
        "takt_compliance": round(takt, 3),
        "bottleneck_station_id": bn_id,
        "bottleneck_station_name": bn_name,
        "next_at_risk_ids": next_ids,
        "next_at_risk_names": next_names,
        "dcp_drift": dcp_drift,
        "buffers": buffers_info,
        "has_data": True,
    }

    return facts


def _build_fallback_summary(facts: Dict[str, Any]) -> str:
    if not facts.get("has_data"):
        return (
            f"**No recent DCP activity for {facts.get('line_name', facts.get('line_id'))}.**\n\n"
            f"No station events were found in the last {facts.get('window_minutes', 0)} minutes. "
            "The line may be idle or data is not being received."
        )

    line_name = facts["line_name"]
    k = facts["window_minutes"]
    takt = facts["takt_compliance"]
    bn_name = facts.get("bottleneck_station_name") or "None"
    next_names = facts.get("next_at_risk_names", [])
    drift = facts.get("dcp_drift", {})
    buffers = facts.get("buffers", [])

    # Identify worst drift station
    drift_station_name = None
    drift_score = None
    if drift:
        sid = max(drift, key=drift.get)
        drift_score = drift[sid]
        drift_station_name = station_display(sid)

    buf_strs: List[str] = []
    for b in buffers:
        name = b["buffer_name"]
        fill = b["fill_ratio"]
        blk = b["blocked_ratio"]
        stv = b["starved_ratio"]
        status_bits = []
        if fill >= 0.9:
            status_bits.append("near-full")
        if stv >= 0.1:
            status_bits.append("often starved")
        if blk >= 0.1:
            status_bits.append("often blocked")
        status_txt = ", ".join(status_bits) if status_bits else "stable"
        buf_strs.append(f"- {name}: {int(fill*100)}% filled, {status_txt}")

    lines: List[str] = []

    # Headline
    lines.append(f"**TAKT overview – {line_name}**")
    lines.append("")
    lines.append(
        f"- TAKT compliance in the last **{k} minutes** is **{takt*100:.1f}%**."
    )
    lines.append(f"- Current DCP constraint station is **{bn_name}**.")
    if next_names:
        lines.append(
            f"- Next stations at risk of becoming constraints: **{', '.join(next_names)}**."
        )

    # DCP drift
    lines.append("")
    lines.append("**DCP behaviour and instability**")
    if drift_station_name:
        lines.append(
            f"- Highest DCP drift score is at **{drift_station_name}** "
            f"(instability score ≈ {drift_score:.1f})."
        )
    else:
        lines.append("- No significant DCP drift detected in the last 30 minutes.")

    # Buffers
    lines.append("")
    lines.append("**Buffer and flow conditions (last snapshot)**")
    if buf_strs:
        lines.extend(buf_strs)
    else:
        lines.append("- No buffer data available for this window.")

    # Interpretation
    lines.append("")
    lines.append("**Interpretation**")
    if takt < 0.9:
        lines.append(
            "- TAKT is below target. The line is losing time at the current constraint and potentially upstream."
        )
    else:
        lines.append(
            "- TAKT is close to target. Remaining losses are mainly micro-stops and short DCP-related disturbances."
        )

    if drift_station_name and bn_name and drift_station_name == bn_name:
        lines.append(
            "- The constraint station is also where DCP drift is highest. This suggests DCP logic, retries, or checks at this station are driving the loss."
        )
    elif drift_station_name:
        lines.append(
            f"- DCP drift is most visible at **{drift_station_name}**, which may soon become the constraint if not addressed."
        )

    if any(b["fill_ratio"] >= 0.9 for b in buffers):
        lines.append(
            "- One or more buffers are persistently near-full, indicating back-pressure towards the constraint."
        )
    if any(b["starved_ratio"] >= 0.1 for b in buffers):
        lines.append(
            "- Some buffers are frequently starved, pointing to upstream instability or component shortages."
        )

    return "\n".join(lines)


def _build_actions(facts: Dict[str, Any]) -> List[Dict[str, Any]]:
    actions: List[Dict[str, Any]] = []

    bn_id = facts.get("bottleneck_station_id")
    dcp_drift = facts.get("dcp_drift", {})
    buffers = facts.get("buffers", [])
    line_id = facts.get("line_id")

    # Action 1: run what-if on bottleneck station, if any
    if bn_id:
        actions.append(
            {
                "type": "run_what_if",
                "params": {
                    "line_id": line_id,
                    "station_id": bn_id,
                    "ct_multiplier": 1.1,
                    "buffer_changes": {},
                },
                "rationale": "Simulate a +10% CT penalty on the current constraint to understand TAKT sensitivity.",
            }
        )

    # Action 2: if a buffer is near-full, propose capacity what-if
    near_full = [b for b in buffers if b["fill_ratio"] >= 0.9]
    if near_full:
        b0 = near_full[0]
        actions.append(
            {
                "type": "run_what_if",
                "params": {
                    "line_id": line_id,
                    "station_id": bn_id,
                    "ct_multiplier": 1.0,
                    "buffer_changes": {b0["buffer_id"]: b0["capacity_qty"] + 2},
                },
                "rationale": f"Temporarily increase capacity of {b0['buffer_name']} by +2 and observe whether TAKT stabilises.",
            }
        )

    # Action 3: if DCP drift is high anywhere, open an investigation task (conceptual)
    if dcp_drift:
        sid = max(dcp_drift, key=dcp_drift.get)
        actions.append(
            {
                "type": "open_investigation",
                "params": {
                    "line_id": line_id,
                    "station_id": sid,
                    "reason": "High DCP drift score (frequent faults/short stops).",
                },
                "rationale": f"Assign a DCP review task to the controls engineer for {station_display(sid)}.",
            }
        )

    return actions


@router.post("/explain", response_model=ExplainOut)
def explain(payload: ExplainIn):
    """
    Explain current TAKT and DCP behaviour for a line, using deterministic
    logic only. We set mode='fallback' so the UI knows no LLM was used.
    """
    try:
        facts = _build_facts(payload.line_id, payload.k_minutes)
        summary = _build_fallback_summary(facts)
        actions = _build_actions(facts)

        return {
            "summary": summary,
            "mode": "fallback",
            "facts": facts,
            "actions": actions,
        }
    except Exception as e:
        log.exception(f"/nl/explain failed for {payload.line_id}: {e}")
        return {
            "summary": "Unable to generate explanation due to an internal error.",
            "mode": "fallback",
            "facts": {"line_id": payload.line_id, "has_data": False},
            "actions": [],
        }
