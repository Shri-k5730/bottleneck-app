from infra.names import station_display, buffer_display, line_display
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from infra.storage import load_recent_events, load_recent_cycles, load_recent_buffers
from domain.opr import buffer_aware_opr
from domain.bottleneck import bottleneck_now
from infra.auth import dev_auth_dependency
from infra.log import get_logger
from infra.state import apply_overrides

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])
log = get_logger("lines")

class Snapshot(BaseModel):
    line_id: str
    opr: float
    bottleneck: str | None
    top3: list[str]
    ts_utc: str | None
    notes: list[str] | None = None
    line_name: str | None = None
    bottleneck_name: str | None = None
    top3_names: list[str] | None = None
@router.get("/{line_id}/snapshot", response_model=Snapshot)
def snapshot(line_id: str):
    notes: list[str] = []
    try:
        ev = load_recent_events(line_id)
        cy = load_recent_cycles(line_id)
        bu = load_recent_buffers(line_id)

        cy_eff, bu_eff, ov_notes = apply_overrides(line_id, cy, bu)
        opr = buffer_aware_opr(ev, bu_eff, 300) if not ev.empty else 0.0
        bn, top3 = (None, []) if (cy_eff.empty or ev.empty) else bottleneck_now(cy_eff, ev)


        if ev.empty:
            notes.append("No station_events found")
        if cy.empty:
            notes.append("No cycle_time found")
        if bu.empty:
            notes.append("No buffers found")

        opr = buffer_aware_opr(ev, bu, 300) if not ev.empty else 0.0
        bn, top3 = (None, []) if (cy.empty or ev.empty) else bottleneck_now(cy, ev)
        ts = ev["ts_utc"].max().isoformat() if not ev.empty else None

        if notes:
            log.warning(f"snapshot({line_id}) with notes={notes}")

        payload = {
            "line_id": line_id,
            "opr": float(opr),
            "bottleneck": bn,
            "top3": top3,
            "ts_utc": ts,
            "notes": notes or None
        }

        # --- enrich with enterprise display names ---
        payload["line_name"] = line_display(payload["line_id"])
        payload["bottleneck_name"] = station_display(payload["bottleneck"])
        payload["top3_names"] = [station_display(s) for s in payload.get("top3", [])]

        return payload

    except Exception as e:
        log.exception(f"snapshot({line_id}) failed: {e}")
        # Return a safe, typed payload instead of 500
        return {
            "line_id": line_id,
            "opr": 0.0,
            "bottleneck": None,
            "top3": [],
            "ts_utc": None,
            "notes": ["internal_error"]
        }
