# Sobe a API (porta 8000) e a tela de revisão (porta 8501) em duas janelas.
# Uso:  .\rodar_local.ps1            (modo real, Azure)
#       .\rodar_local.ps1 -Fake      (modo de teste, sem Azure)
param([switch]$Fake)
$raiz = $PSScriptRoot
$modo = if ($Fake) { "fake" } else { "azure" }
$azBin = "C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin"
$cmdApi = "`$env:PATH += ';$azBin'; `$env:MODO_SERVICOS='$modo'; Set-Location '$raiz'; & '$raiz\.venv\Scripts\python.exe' -m uvicorn app.main:app --port 8000"
$cmdUi  = "Set-Location '$raiz'; & '$raiz\.venv\Scripts\python.exe' -m streamlit run app/ui/revisao.py"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $cmdApi
Start-Sleep 3
Start-Process powershell -ArgumentList "-NoExit", "-Command", $cmdUi
Write-Host "API: http://localhost:8000/docs   Tela: http://localhost:8501   (modo: $modo)"
