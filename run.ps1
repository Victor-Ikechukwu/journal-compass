# Start Journal Compass on http://localhost:8000
# Creates the virtual environment on first run (needs uv: https://docs.astral.sh/uv/).
# Any SCImago (scimagojr*.csv) or DOAJ (*doaj*.csv / journalcsv*.csv) export saved in data\raw
# is imported automatically when it is newer than the last import.
Set-Location -LiteralPath $PSScriptRoot
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    uv venv .venv --python 3.12
    uv pip install --python .venv\Scripts\python.exe -r requirements.txt
}

function Import-Newest($pattern, $script, $out) {
    $src = Get-ChildItem -Path "data\raw" -Filter "*.csv" -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match $pattern } | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($src -and (-not (Test-Path $out) -or $src.LastWriteTime -gt (Get-Item $out).LastWriteTime)) {
        Write-Host "Importing $($src.Name)..."
        .venv\Scripts\python.exe -I $script $src.FullName
    }
}
Import-Newest "(?i)scimago" "scripts\import_sjr.py" "data\sjr.json"
Import-Newest "(?i)doaj|journalcsv" "scripts\import_doaj.py" "data\doaj_index.json"

# Free Web of Science status from Wikidata (refreshed every 30 days)
$wd = "data\wos_wikidata.json"
if (-not (Test-Path $wd) -or (Get-Item $wd).LastWriteTime -lt (Get-Date).AddDays(-30)) {
    Write-Host "Refreshing Web of Science status from Wikidata..."
    .venv\Scripts\python.exe scripts\import_wikidata_wos.py
}

# JCR exports (Impact Factor) and Scopus source lists (CiteScore), CSV or XLSX
function Import-All($pattern, $script, $out) {
    $files = Get-ChildItem -Path "data\raw" -File -ErrorAction SilentlyContinue |
        Where-Object { $_.Name -match $pattern -and $_.Extension -match '(?i)\.(csv|xlsx)$' }
    if ($files -and (-not (Test-Path $out) -or ($files | Where-Object { $_.LastWriteTime -gt (Get-Item $out).LastWriteTime }))) {
        Remove-Item $out -ErrorAction SilentlyContinue
        Write-Host "Importing $($files.Count) file(s) with $script..."
        .venv\Scripts\python.exe -I $script @($files | ForEach-Object { $_.FullName })
    }
}
Import-All "(?i)jcr" "scripts\import_jcr.py" "data\jcr.json"
Import-All "(?i)citescore|scopus|ext_list" "scripts\import_scopus.py" "data\scopus.json"

# Clarivate MJL collection lists (scie*.csv, ssci*.csv, ahci*.csv, esci*.csv) -> Web of Science flags
$wos = Get-ChildItem -Path "data\raw" -Filter "*.csv" -ErrorAction SilentlyContinue | Where-Object { $_.Name -match '(?i)scie|ssci|ahci|esci' }
if ($wos -and (-not (Test-Path "data\wos.json") -or ($wos | Where-Object { $_.LastWriteTime -gt (Get-Item "data\wos.json").LastWriteTime }))) {
    Remove-Item "data\wos.json" -ErrorAction SilentlyContinue
    Write-Host "Importing Web of Science lists..."
    .venv\Scripts\python.exe -I scripts\import_wos.py @($wos | ForEach-Object { $_.FullName })
}

.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
