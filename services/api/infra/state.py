from __future__ import annotations
from typing import Dict
from threading import RLock

# Structure:
# overrides = {
#   "<line_id>": {
#       "impairments": {"S7": 1.2, ...},
#       "buffers": {"B23": 15, ...}
#   }
# }
_overrides: Dict[str, Dict] = {}
_lock = RLock()

def get_overrides(line_id: str) -> Dict:
    with _lock:
        return _overrides.get(line_id, {"impairments": {}, "buffers": {}}).copy()

def set_impairment(line_id: str, station_id: str, multiplier: float):
    with _lock:
        cur = _overrides.setdefault(line_id, {"impairments": {}, "buffers": {}})
        cur["impairments"][station_id] = float(multiplier)

def set_buffer(line_id: str, buffer_id: str, capacity_qty: int):
    with _lock:
        cur = _overrides.setdefault(line_id, {"impairments": {}, "buffers": {}})
        cur["buffers"][buffer_id] = int(capacity_qty)

def clear_overrides(line_id: str) -> None:
    with _lock:
        _overrides.pop(line_id, None)
        
import pandas as pd

def apply_overrides(line_id: str, cy: pd.DataFrame, bu: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Return (cycles', buffers', debug_notes) with overrides applied."""
    ov = get_overrides(line_id)
    notes = {}
    cy2 = cy
    bu2 = bu

    # impairments
    if not cy.empty and ov["impairments"]:
        cy2 = cy.copy()
        def _adj(row):
            mult = ov["impairments"].get(row["station_id"], 1.0)
            return row["ct_ms"] * mult
        cy2["ct_ms"] = cy2.apply(_adj, axis=1)
        notes["impairments"] = ov["impairments"]

    # buffers
    if not bu.empty and ov["buffers"]:
        bu2 = bu.copy()
        for bid, cap in ov["buffers"].items():
            mask = bu2["buffer_id"].eq(bid)
            bu2.loc[mask, "capacity_qty"] = int(cap)
        notes["buffers"] = ov["buffers"]

    return cy2, bu2, notes
