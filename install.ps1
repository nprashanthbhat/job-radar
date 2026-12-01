# Job Radar — One-Command Installer for Windows (PowerShell)
# Usage: .\install.ps1 [auto|antigravity|claude|codex|cursor|all]

param(
  [string]$Target = "auto"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

function Copy-CleanRepo {
  param([string]$Dest)
  if (Test-Path $Dest) { Remove-Item -Recurse -Force $Dest }
  New-Item -ItemType Directory -Force -Path $Dest | Out-Null
  Get-ChildItem -Path $ScriptDir -Force | Where-Object {
    $_.Name -notin @(".git", "__pycache__")
  } | ForEach-Object {
    Copy-Item -Path $_.FullName -Destination (Join-Path $Dest $_.Name) -Recurse -Force
  }
  # On Windows, switch python3 -> python in hooks.json if python3 is unavailable
  if (-not (Get-Command python3 -ErrorAction SilentlyContinue) -and (Get-Command python -ErrorAction SilentlyContinue)) {
    foreach ($hookFile in @((Join-Path $Dest "hooks.json"), (Join-Path $Dest ".claude-plugin\hooks.json"))) {
      if (Test-Path $hookFile) {
        (Get-Content $hookFile -Raw) -replace "python3 ", "python " | Set-Content $hookFile -Encoding UTF8
      }
    }
  }
}

function Install-SkillsOnly {
  param([string]$SkillsRoot)
  $SupportDir = Join-Path $env:USERPROFILE ".job-radar\repo"
  Copy-CleanRepo -Dest $SupportDir
  New-Item -ItemType Directory -Force -Path $SkillsRoot | Out-Null
  foreach ($skill in @("job-radar-setup", "job-radar-scan")) {
    $SkillDest = Join-Path $SkillsRoot $skill
    if (Test-Path $SkillDest) { Remove-Item -Recurse -Force $SkillDest }
    Copy-Item -Path (Join-Path $SupportDir "skills\$skill") -Destination $SkillDest -Recurse -Force
  }
}

Write-Host ""
Write-Host "=== Job Radar Installer (Windows) ===" -ForegroundColor Cyan
Write-Host ""

if (-not (Get-Command python -ErrorAction SilentlyContinue) -and -not (Get-Command python3 -ErrorAction SilentlyContinue)) {
  Write-Host "WARNING: Python was not found in PATH." -ForegroundColor Yellow
  Write-Host "Install Python 3.9+ from https://www.python.org/downloads/ (check 'Add Python to PATH')."
  Write-Host ""
}

$InstalledAny = $false

if ($Target -in @("auto", "all", "antigravity")) {
  if ($Target -in @("antigravity", "all") -or (Test-Path (Join-Path $env:USERPROFILE ".gemini"))) {
    $Dest = Join-Path $env:USERPROFILE ".gemini\config\plugins\job-radar"
    Copy-CleanRepo -Dest $Dest
    Write-Host "[OK] Installed for Antigravity  -> $Dest" -ForegroundColor Green
    $InstalledAny = $true
  }
}

if ($Target -in @("auto", "all", "claude")) {
  if ($Target -in @("claude", "all") -or (Test-Path (Join-Path $env:USERPROFILE ".claude"))) {
    $Dest = Join-Path $env:USERPROFILE ".claude\skills"
    Install-SkillsOnly -SkillsRoot $Dest
    Write-Host "[OK] Installed for Claude Code  -> $Dest\job-radar-{setup,scan}" -ForegroundColor Green
    $InstalledAny = $true
  }
}

if ($Target -in @("auto", "all", "codex")) {
  if ($Target -in @("codex", "all") -or (Test-Path (Join-Path $env:USERPROFILE ".codex"))) {
    $Dest = Join-Path $env:USERPROFILE ".codex\skills"
    Install-SkillsOnly -SkillsRoot $Dest
    Write-Host "[OK] Installed for OpenAI Codex -> $Dest\job-radar-{setup,scan}" -ForegroundColor Green
    $InstalledAny = $true
  }
}

if ($Target -in @("auto", "all", "cursor")) {
  if ($Target -in @("cursor", "all") -or (Test-Path (Join-Path $env:USERPROFILE ".cursor"))) {
    $Dest = Join-Path $env:USERPROFILE ".cursor\skills"
    Install-SkillsOnly -SkillsRoot $Dest
    Write-Host "[OK] Installed for Cursor       -> $Dest\job-radar-{setup,scan}" -ForegroundColor Green
    $InstalledAny = $true
  }
}

if (-not $InstalledAny) {
  $Dest = Join-Path $env:USERPROFILE ".gemini\config\plugins\job-radar"
  Copy-CleanRepo -Dest $Dest
  Write-Host "[OK] Installed to default Antigravity path -> $Dest" -ForegroundColor Green
  Write-Host "     Tip: You can also run: .\install.ps1 claude | codex | cursor | all"
}

Write-Host ""
Write-Host "Next Step:" -ForegroundColor Cyan
Write-Host '  Open your AI coding app (Antigravity, Claude Code, Codex, or Cursor) and type:'
Write-Host '  "Set up my automated Job Radar profile and schedule"' -ForegroundColor White
Write-Host ""
