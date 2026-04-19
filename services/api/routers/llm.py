from fastapi import APIRouter, Depends
from infra.auth import dev_auth_dependency
from ml.local_llm import _try_load

router = APIRouter(dependencies=[Depends(dev_auth_dependency)])

@router.get("/health")
def health():
    ok = _try_load()
    return {"ok": bool(ok)}
