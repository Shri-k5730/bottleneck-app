from fastapi import APIRouter
from infra.auth import mint_dev_token

router = APIRouter()

@router.get("/token")
def token():
    # Rotate a fresh 8h token on request (local dev only)
    t = mint_dev_token()
    try:
        with open("../../.dev_token","w") as f:
            f.write(t)
    except Exception:
        pass
    return {"token": t}
