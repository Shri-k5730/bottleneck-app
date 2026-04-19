from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any
import numpy as np

from infra.auth import dev_auth_dependency
from ml.bn_model import load_model, latest_feature_row

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])

class MLRequest(BaseModel):
    line_id: str = "LINE_A"
    top_k: int = 3

class MLResponse(BaseModel):
    minute_iso: str
    predicted: str | None
    topk: List[Dict[str, Any]]
    deterministic: Dict[str, Any]

@router.post("/bottleneck/predict", response_model=MLResponse)
def predict(req: MLRequest):
    X, minute_iso, deterministic = latest_feature_row(req.line_id)
    if X.empty:
        return {"minute_iso":"", "predicted":None, "topk":[], "deterministic":deterministic}

    model_pack = load_model()
    if model_pack is None:
        raise HTTPException(status_code=503, detail="Model not available. Train first.")

    model, features, classes = model_pack
    X = X.reindex(columns=features, fill_value=0.0)

    proba = model.predict_proba(X)[0]
    idx_sorted = np.argsort(proba)[::-1]
    k = min(req.top_k, len(idx_sorted))
    top = [{"label": str(classes[i]), "prob": float(proba[i])} for i in idx_sorted[:k]]
    predicted = str(classes[int(idx_sorted[0])])

    return {"minute_iso": minute_iso, "predicted": predicted, "topk": top, "deterministic": deterministic}
