param(
  [Parameter(Mandatory=$true)][ValidatePattern('^[a-zA-Z0-9_-]+$')][string]$Run,
  [switch]$Install,
  [switch]$Intake
)
$ErrorActionPreference="Stop"
$project=(Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$runtime=Join-Path $env:LOCALAPPDATA "ATHENA-Olympus\Methods-Q1-runtime"
$python=Join-Path $runtime "Scripts\python.exe"
Push-Location $project
try {
  if($Install) {
    if(Test-Path -LiteralPath $runtime){throw "Use an empty runtime path. Existing installations are preserved."}
    uv venv --python 3.13.18 $runtime
    if($LASTEXITCODE){throw "Python installation failed"}
    uv pip install --link-mode copy --python $python -r "$PSScriptRoot\qualification-requirements.txt"
    if($LASTEXITCODE){throw "Dependency installation failed"}
  }
  uv pip check --python $python
  if($LASTEXITCODE){throw "Dependency mismatch"}
  $env:OLYMPUS_PYTHON=$python
  $homeDir=Join-Path $env:LOCALAPPDATA "ATHENA-Olympus"
  $study=Join-Path $homeDir $Run
  $out=Join-Path $homeDir "$Run-review"
  foreach($path in @($study,$out,"$out.zip")){
    if(Test-Path -LiteralPath $path){throw "Existing run or export at $path"}
  }
  $lock=Get-Content -LiteralPath "$PSScriptRoot\qualification.json" -Raw | ConvertFrom-Json
  foreach($sha in @($lock.titan,$lock.code,$lock.nexus,$lock.baseline)){
    git cat-file -e "$sha^{commit}"
    if($LASTEXITCODE){throw "Missing Git commit $sha"}
  }
  if(-not $env:OLYMPUS_AUTHOR){$env:OLYMPUS_AUTHOR="$env:USERPROFILE\.codex\worktrees\athena\vce-exam-classifier"}
  Push-Location $env:OLYMPUS_AUTHOR
  try {
    $status=& "D:\workshop\vce-corpus.cmd" ATHENA status
    if($LASTEXITCODE){throw "Gateway rejected"}
    $gate=$status | ConvertFrom-Json
    if($gate.role -cne "ATHENA" -or $gate.version -cne "cc1-d7190edc0269-40731c7fc171"){throw "CC1 mismatch"}
  } finally {Pop-Location}
  & "$PSScriptRoot\start.cmd" cohort $Run
  if($LASTEXITCODE){throw "Cohort interrupted"}
  $attempts=Get-Content -LiteralPath "$study\summary.json" -Raw | ConvertFrom-Json
  if(@($attempts | Where-Object { $_.failed }).Count -or $attempts.Count -ne 15){throw "Review all failed attempts before export"}
  & "$PSScriptRoot\start.cmd" export $Run "$Run-review"
  if($LASTEXITCODE){throw "Review export failed"}
  if($Intake){
    & "$PSScriptRoot\start.cmd" intake $Run
    if($LASTEXITCODE){throw "Queue import failed"}
  }
  Get-FileHash -LiteralPath "$out.zip"
  Write-Output "Internal reprint only. Production HOLD."
} finally {Pop-Location}
