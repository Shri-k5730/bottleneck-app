# Manufacturing Bottleneck App — Local Offline Demo

## What it is
- **Streamlit UI** (local)
- **FastAPI service** with dev JWT auth
- **Deterministic simulator** writing Parquet snapshots (no external brokers)
- **Replaceable connectors** later (Kafka/MQTT, S3/ADLS, OIDC JWKS)

## Prereqs
- Windows + VS Code
- Python 3.11
- Two venvs: `.venv_api` in `services/api`, `.venv_ui` in `services/streamlit`

## One-time setup
1. Generate initial dummy data:
   ```powershell
   cd services\api
   . .\.venv_api\Scripts\Activate.ps1
   python -m workers.simulator
