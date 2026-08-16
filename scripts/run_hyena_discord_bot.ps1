# Hyena manual-check Discord bot (buttons for V / 1G / aka7)
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot
$env:PYTHONPATH = "src"
python scripts/run_hyena_discord_bot.py
