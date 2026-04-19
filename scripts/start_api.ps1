# --- API env ---
$env:LLM_MODE = "on"
$env:TINYLLAMA_HOME = "C:\Users\suu928948\myproject\models\tinyllama"

# activate venv & run
cd $PSScriptRoot\..\services\api
. .\.venv_api\Scripts\Activate.ps1
python .\main.py