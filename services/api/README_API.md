# API surface for Manufacturing Bottleneck App

## Public endpoints (used by UI)

- GET  /healthz
- GET  /lines/{line_id}/snapshot
- GET  /analytics/{line_id}/analytics
- POST /what-if/run
- POST /ml/bottleneck/predict
- POST /nl/explain
- POST /actions/execute

## Internal modules (not to be imported by UI)

- infra.*
- domain.*
- train.*
- workers.*
- ml.*
