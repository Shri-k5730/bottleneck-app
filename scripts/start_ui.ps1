Param()
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass | Out-Null
. .\env.local.ps1
. .\services\streamlit\.venv_ui\Scripts\Activate.ps1
cd .\services\streamlit
$env:API_URL = "http://localhost:8000"
streamlit run app.py --server.baseUrlPath "apps/bottleneck" --server.address "localhost" --server.port 8501

