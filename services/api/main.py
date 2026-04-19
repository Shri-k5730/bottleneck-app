import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from routers import lines, what_if, healthz_ext, dev, analytics, ml, explain, meta, actions, llm
from infra.auth import mint_dev_token

app = FastAPI(title="Bottleneck API (Local)")

# CORS for local dev (Streamlit + potential React dev)
origins = [
    "http://localhost:3000",
    "http://localhost:8501",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:8501",
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["Authorization", "Content-Type"],
)

# Routers
app.include_router(lines.router,      prefix="/lines")
app.include_router(what_if.router,    prefix="/what-if")
app.include_router(healthz_ext.router, prefix="/healthz")
app.include_router(dev.router,        prefix="/dev")
app.include_router(analytics.router,  prefix="/analytics")
app.include_router(actions.router, prefix="/actions")
app.include_router(llm.router, prefix="/nl/llm")

@app.get("/healthz")
def healthz():
    return "ok"

if __name__ == "__main__":
    token = mint_dev_token()
    print("DEV_TOKEN:", token)
    # Persist for Streamlit to read
    with open("../../.dev_token", "w") as f:
        f.write(token)
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
app.include_router(ml.router, prefix="/ml")
app.include_router(explain.router, prefix="/nl")
app.include_router(meta.router, prefix="/meta")
