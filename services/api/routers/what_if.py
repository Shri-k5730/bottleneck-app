from fastapi import APIRouter, Depends
from pydantic import BaseModel
import pandas as pd
import numpy as np

from infra.storage import load_recent_events, load_recent_cycles, load_recent_buffers
from domain.opr import buffer_aware_opr
from domain.bottleneck import bottleneck_now   # <-- missing before
from infra.auth import dev_auth_dependency

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])

class WhatIfIn(BaseModel):
    line_id: str
    impairments: dict[str, float] = {}    # e.g., {"S3": 1.2}  +20% CT
    buffer_changes: dict[str, int] = {}   # e.g., {"B23": 15}  new capacity

class WhatIfOut(BaseModel):
    projected_opr: float
    notes: list[str]

@router.post("/run", response_model=WhatIfOut)
def run(payload: WhatIfIn):
    ev = load_recent_events(payload.line_id)
    cy = load_recent_cycles(payload.line_id)
    bu = load_recent_buffers(payload.line_id)

    notes: list[str] = []

    # --- apply CT impairments (works on a copy) ---
    if not cy.empty and payload.impairments:
        cy = cy.copy()
        def _adj(row):
            mult = payload.impairments.get(row["station_id"], 1.0)
            return row["ct_ms"] * mult
        cy["ct_ms"] = cy.apply(_adj, axis=1)
        for sid, m in payload.impairments.items():
            notes.append(f"{sid} {m:.2f}")

    # --- apply buffer capacity overrides (copy) ---
    if not bu.empty and payload.buffer_changes:
        bu = bu.copy()
        for bid, cap in payload.buffer_changes.items():
            mask = bu["buffer_id"].eq(bid)
            bu.loc[mask, "capacity_qty"] = int(cap)
            notes.append(f"{bid} capacity {cap}")

    # --- baseline OPR using same method/window as snapshot (5 min) ---
    base_opr = buffer_aware_opr(ev, bu, window_s=300) if not ev.empty else 0.0

    # --- compute BN before/after (CT-aware) for sensitivity scaling ---
    bn_before, _ = bottleneck_now(load_recent_cycles(payload.line_id), ev)  # baseline CT
    bn_after, _  = bottleneck_now(cy.copy() if not cy.empty else cy, ev.copy())

    def mean_ct(df: pd.DataFrame, sid: str | None) -> float:
        if df.empty or sid is None:
            return np.nan
        g = df[df["station_id"] == sid]
        return float(g["ct_ms"].mean()) if not g.empty else np.nan

    ct_before = mean_ct(load_recent_cycles(payload.line_id), bn_before)
    ct_after  = mean_ct(cy, bn_after)

    proj = base_opr
    if np.isfinite(ct_before) and np.isfinite(ct_after) and ct_after > 0:
        # If BN got slower, scale OPR down; if faster, scale up but cap at 1.0
        scale = min(1.0, max(0.0, ct_before / ct_after))
        proj = float(round(base_opr * scale, 4))

    if bn_before:
        notes.append(f"Baseline BN {bn_before} CT≈{ct_before:.0f} ms")
    if bn_after:
        notes.append(f"Impaired BN {bn_after} CT≈{ct_after:.0f} ms")
    if proj != base_opr:
        notes.append(f"OPR scaled {base_opr:.3f} → {proj:.3f}")

    return {"projected_opr": proj, "notes": notes}
