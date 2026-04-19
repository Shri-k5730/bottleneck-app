from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Any, Dict

from infra.auth import dev_auth_dependency
from infra.log import get_logger
from routers import what_if  # our existing what-if router

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])
log = get_logger("actions")


class ActionIn(BaseModel):
    type: str
    params: Dict[str, Any] = {}


@router.post("/execute")
def execute(action: ActionIn):
    """
    Dispatch simple actions triggered from the UI.

    Supported:
      - run_what_if: calls the /what-if/run logic
      - open_investigation: stub; just logs and returns ok
    """
    t = action.type
    p = action.params or {}

    if t == "run_what_if":
        line_id = p.get("line_id")
        if not line_id:
            raise HTTPException(status_code=400, detail="line_id required for run_what_if")

        station_id = p.get("station_id")
        ct_multiplier = float(p.get("ct_multiplier", 1.0))
        buffer_changes = p.get("buffer_changes") or {}

        impairments: Dict[str, float] = {}
        if station_id:
            impairments[station_id] = ct_multiplier

        wi_payload = what_if.WhatIfIn(
            line_id=line_id,
            impairments=impairments,
            buffer_changes={k: int(v) for k, v in buffer_changes.items()},
        )
        wi_result = what_if.run(wi_payload)

        return {"ok": True, "result": wi_result}

    elif t == "open_investigation":
        station_id = p.get("station_id")
        reason = p.get("reason", "High DCP drift score")

        log.info(
            f"[open_investigation] line={p.get('line_id')} "
            f"station={station_id} reason={reason}"
        )

        # In a real deployment, this would open a ticket in JIRA/ServiceNow.
        return {
            "ok": True,
            "result": {
                "status": "stubbed",
                "message": "Investigation would be opened in JIRA/ServiceNow in production.",
                "station_id": station_id,
                "reason": reason,
            },
        }

    else:
        raise HTTPException(status_code=400, detail=f"Unsupported action type: {t}")
