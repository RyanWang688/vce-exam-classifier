# Export Word papers to PDF with Word itself (the reference rendering of the original), for fidelity review only.
# Local only: the PDFs contain exam content and stay outside the repository. Opens each file read-only, macros off,
# no dialogs. Each file gets a fresh Word instance with a time limit, so one blocked file cannot hang the batch;
# only the Word process this script started is stopped on timeout.
# Usage: powershell -NoProfile -File tools/corpus/export_docx_pdf.ps1 -List <json [{rel, base, sha12}]> -Out <dir> [-TimeoutSec 90]
param([Parameter(Mandatory = $true)][string]$List, [Parameter(Mandatory = $true)][string]$Out, [int]$TimeoutSec = 90)
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..\tmp-fixtures')).Path
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$items = Get-Content -Raw -Encoding UTF8 $List | ConvertFrom-Json
foreach ($it in $items) {
  $target = Join-Path $Out ($it.sha12 + '.pdf')
  if (Test-Path $target) { continue }
  $src = (Resolve-Path (Join-Path (Join-Path $root $it.base) $it.rel)).Path
  $before = @(Get-Process WINWORD -ErrorAction SilentlyContinue | ForEach-Object Id)
  $job = Start-Job -ArgumentList $src, $target -ScriptBlock {
    param($src, $target)
    $word = New-Object -ComObject Word.Application
    $word.Visible = $false
    $word.DisplayAlerts = 0
    $word.AutomationSecurity = 3          # msoAutomationSecurityForceDisable: no macros
    try {
      # FileName, ConfirmConversions, ReadOnly, AddToRecentFiles, PasswordDocument, PasswordTemplate, Revert,
      # WritePasswordDocument, WritePasswordTemplate, Format, Encoding, Visible, OpenAndRepair, DocumentDirection, NoEncodingDialog
      $doc = $word.Documents.Open($src, $false, $true, $false, '', '', $false, '', '', 0, [Type]::Missing, $false, $false, 0, $true)
      $doc.ExportAsFixedFormat($target, 17)
      $doc.Close(0)
      'ok'
    } finally { $word.Quit() }
  }
  if (Wait-Job $job -Timeout $TimeoutSec) {
    $r = Receive-Job $job -ErrorAction SilentlyContinue
    Write-Output "$($it.sha12) $r $($it.rel)"
  } else {
    Stop-Job $job
    $mine = @(Get-Process WINWORD -ErrorAction SilentlyContinue | Where-Object { $before -notcontains $_.Id })
    $mine | Stop-Process -Force -Confirm:$false
    Write-Output "$($it.sha12) TIMEOUT (stopped $($mine.Count) Word process started for it) $($it.rel)"
  }
  Remove-Job $job -Force
}
