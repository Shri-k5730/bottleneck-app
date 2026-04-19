import os, time, jwt
from fastapi import Header, HTTPException

SECRET = os.environ.get("JWT_DEV_SECRET", "devlocal-signing-key")

def dev_auth_dependency(authorization: str = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Missing bearer token")
    token = authorization.split()[1]
    try:
        claims = jwt.decode(token, SECRET, algorithms=["HS256"])
        if claims.get("exp", 0) < time.time():
            raise Exception("expired")
        return claims
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid token")

def mint_dev_token(sub="demo@ttl.ai", roles=("viewer",)):
    exp = int(time.time()) + 3600*8  # 8 hours
    return jwt.encode({"sub": sub, "roles": list(roles), "exp": exp}, SECRET, algorithm="HS256")
