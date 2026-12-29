# Optional: let Microsoft Word fill the contents list and export docs/REPORT.pdf.
# Close REPORT.docx in Word before running this.
$ErrorActionPreference = "Stop"
$docx = Join-Path (Resolve-Path (Join-Path $PSScriptRoot "..\docs")).Path "REPORT.docx"
$work = Join-Path $env:TEMP ("report_" + $PID + ".docx")
Copy-Item $docx $work
$word = New-Object -ComObject Word.Application      # a separate, invisible instance
try {
    $word.DisplayAlerts = 0
    $doc = $word.Documents.Open($work, $false, $false, $false)
    $doc.TablesOfContents.Item(1).Update()
    $doc.SaveAs2("$work.new.docx", 16)
    $doc.ExportAsFixedFormat(($docx -replace "docx$", "pdf"), 17)
    "Pages: " + $doc.ComputeStatistics(2)
    $doc.Close($false)
} finally { $word.Quit() }
Copy-Item -Force "$work.new.docx" $docx
Remove-Item $work, "$work.new.docx"
