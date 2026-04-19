# ---- Local environment for Bottleneck App (edit as needed) ----
# Absolute path to your Parquet snapshots:
$env:OBJECT_STORE_PATH = "C:\Users\suu928948\myproject\bottleneck-app\data\bronze"

# API base (local)
$env:API_URL = "http://localhost:8000"

# DEV token: paste the value printed by API on startup each session.
# Example (replace the placeholder below each time you restart the API):
$env:DEV_TOKEN = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJkZW1vQHR0bC5haSIsInJvbGVzIjpbInZpZXdlciJdLCJleHAiOjE3NjI0NTk5NTR9.Vgjp_0qFXasJlkte4Htxf2Jnk81TrdQl3d-AdUjUjfY"

# One-session PowerShell policy for venv activation:
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass | Out-Null
