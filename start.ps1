# start.ps1 - CryptoPaperBot launcher
# Auto-frees port 3001 then starts the bot.

$port = 3001
$pid_on_port = (netstat -ano | Select-String ":$port\s+\S+\s+LISTENING") -replace '.*\s(\d+)$','$1'

if ($pid_on_port) {
    Write-Host "Port $port in use by PID $pid_on_port - killing..." -ForegroundColor Yellow
    taskkill /PID $pid_on_port /F | Out-Null
    Start-Sleep 1
    Write-Host "Port freed." -ForegroundColor Green
} else {
    Write-Host "Port $port is free." -ForegroundColor Green
}

Write-Host ""
Write-Host "Starting CryptoPaperBot..." -ForegroundColor Cyan
.\venv\Scripts\python.exe src\main.py
