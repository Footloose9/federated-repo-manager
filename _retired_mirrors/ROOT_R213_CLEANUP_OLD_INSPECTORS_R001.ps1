$ids = @(10384,19672,21024)
foreach ($id in $ids) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue }
Write-Output "INSPECTION_PROCESS_CLEANUP_ATTEMPTED"
