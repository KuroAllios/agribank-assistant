# Windows side: build the two installers. Downloads are cached in .cache\; re-runs skip done steps.
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1 [-Target app|docling|all] [-RuntimeOnly]
#
# app      Agribank Assistant: runtime\ (Python + the app's packages, PostgreSQL + pgvector, app,
#          web) bundled by Tauri into an NSIS installer.
# docling  Agribank Docling add-on: runtime-docling\ (Python + Docling + CPU PyTorch, models,
#          server.py) zipped into a small NSIS installer that unpacks it (docling-addon\installer.nsi).
param([ValidateSet("app", "docling", "all")] [string]$Target = "all", [switch]$RuntimeOnly)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"   # Invoke-WebRequest is very slow with the progress bar
$Root = Split-Path $PSScriptRoot -Parent
$Cache = Join-Path $Root ".cache"
$Dist = Join-Path $Root "dist"
$Version = "0.1.0"

$PythonUrl = "https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16+20261215-x86_64-pc-windows-msvc-install_only.tar.gz"
$PgUrl = "https://get.enterprisedb.com/postgresql/postgresql-17.12-1-windows-x64-binaries.zip"
$PgvectorTag = "v1.0.0"

$cargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
if ((Test-Path $cargoBin) -and ($env:Path -notlike "*$cargoBin*")) { $env:Path = "$cargoBin;$env:Path" }

function Step($msg) { Write-Host "==> $msg" -ForegroundColor Cyan }
function Fetch($url, $name) {
    $p = Join-Path $Cache $name
    if (-not (Test-Path $p)) {
        Step "download $name"
        Invoke-WebRequest $url -OutFile "$p.part" -UseBasicParsing
        Move-Item "$p.part" $p
    }
    return $p
}
function Run($exe) {
    # Native tools log progress on stderr; with "Stop", PowerShell 5.1 turns that into an error
    # when output is redirected. Judge by the exit code instead.
    $ErrorActionPreference = "Continue"
    & $exe @args 2>&1 | ForEach-Object { "$_" }
    if ($LASTEXITCODE -ne 0) { throw "$exe failed ($LASTEXITCODE)" }
}
function Size($dir) { "{0:N2} GB" -f ((Get-ChildItem $dir -Recurse -File | Measure-Object Length -Sum).Sum / 1GB) }

# Python standalone in $Rt\python with $Requirements installed. Reinstalled when they change.
function Python($Rt, $Requirements, [string[]]$PipArgs) {
    $py = Join-Path $Rt "python\python.exe"
    $marker = Join-Path $Rt "python\.requirements"
    $want = (Get-FileHash $Requirements).Hash
    if ((Test-Path $marker) -and ((Get-Content $marker) -eq $want)) { return $py }
    if (Test-Path (Join-Path $Rt "python")) { Remove-Item (Join-Path $Rt "python") -Recurse -Force }
    $tgz = Fetch $PythonUrl "python.tar.gz"
    Step "extract Python to $Rt"
    tar -xzf $tgz -C $Rt
    Step "install packages ($Requirements)"
    Run $py -m pip install --disable-pip-version-check --no-warn-script-location -q -r $Requirements @PipArgs | Out-Host
    # Not needed at run time: headers and static libraries of PyTorch, tests. (Not torch\testing:
    # torch.jit imports it, and Docling's layout model uses torch.jit.)
    $sp = Join-Path $Rt "python\Lib\site-packages"
    foreach ($p in @("torch\include", "torch\lib\*.lib")) {
        Get-ChildItem (Join-Path $sp $p) -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
    }
    Get-ChildItem $sp -Directory -Recurse -Filter tests -ErrorAction SilentlyContinue |
        Where-Object { $_.FullName -notmatch "\\(sklearn|scipy|torch)\\" } |
        Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
    Set-Content $marker $want
    return $py
}

New-Item -ItemType Directory -Force $Cache, $Dist | Out-Null

# ---------------------------------------------------------------- Agribank Assistant
if ($Target -in "app", "all") {
    $Rt = Join-Path $Root "runtime"
    New-Item -ItemType Directory -Force $Rt | Out-Null
    $Py = Python $Rt (Join-Path $Root "backend\requirements.txt") @()
    # From before Docling became an add-on.
    Remove-Item (Join-Path $Rt "models") -Recurse -Force -ErrorAction SilentlyContinue

    # PostgreSQL + pgvector
    $PgFull = Join-Path $Cache "pgsql"
    if (-not (Test-Path (Join-Path $PgFull "bin\pg_ctl.exe"))) {
        $zip = Fetch $PgUrl "pgsql.zip"
        Step "extract PostgreSQL"
        tar -xf $zip -C $Cache
    }
    if (-not (Test-Path (Join-Path $PgFull "lib\vector.dll"))) {
        $src = Join-Path $Cache "pgvector"
        if (-not (Test-Path $src)) {
            Step "fetch pgvector $PgvectorTag"
            $z = Fetch "https://github.com/pgvector/pgvector/archive/refs/tags/$PgvectorTag.zip" "pgvector.zip"
            tar -xf $z -C $Cache
            Move-Item (Join-Path $Cache ("pgvector-" + $PgvectorTag.TrimStart("v"))) $src
        }
        Step "build pgvector"
        $vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
        $vs = & $vswhere -latest -products * -property installationPath
        $vcvars = Join-Path $vs "VC\Auxiliary\Build\vcvars64.bat"
        cmd /c "call `"$vcvars`" >nul && cd /d `"$src`" && set PGROOT=$PgFull&& nmake /nologo /F Makefile.win && nmake /nologo /F Makefile.win install"
        if ($LASTEXITCODE -ne 0) { throw "pgvector build failed" }
    }
    $Pg = Join-Path $Rt "pgsql"
    if (-not (Test-Path (Join-Path $Pg "bin\pg_ctl.exe"))) {
        Step "copy PostgreSQL (server only)"
        foreach ($d in @("bin", "lib", "share")) {
            Copy-Item (Join-Path $PgFull $d) (Join-Path $Pg $d) -Recurse -Force
        }
        Get-ChildItem (Join-Path $Pg "bin") -Include "pgAdmin*", "stackbuilder*", "*.pdb" -Recurse |
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
        Get-ChildItem (Join-Path $Pg "lib") -Filter "*.lib" | Remove-Item -Force
    }

    # The app and its web frontend (always refreshed)
    Step "copy app"
    $App = Join-Path $Rt "app"
    if (Test-Path $App) { Remove-Item $App -Recurse -Force }
    Copy-Item (Join-Path $Root "backend\app") $App -Recurse
    Get-ChildItem $App -Directory -Recurse -Filter __pycache__ | Remove-Item -Recurse -Force
    $Web = Join-Path $Rt "web"
    if (Test-Path $Web) { Remove-Item $Web -Recurse -Force }
    Copy-Item (Join-Path $Root "frontend\out") $Web -Recurse
    # The app runs with PYTHONDONTWRITEBYTECODE, so start-up uses these .pyc files.
    Step "compile Python"
    & $Py -m compileall -q -j 0 (Join-Path $Rt "python\Lib") $App | Out-Null
    Write-Host "app runtime: $(Size $Rt)"

    if (-not $RuntimeOnly) {
        Step "build Agribank Assistant installer"
        Push-Location (Join-Path $Root "shell")
        try {
            if (-not (Get-Command cargo-tauri -ErrorAction SilentlyContinue)) {
                Run cargo install tauri-cli --version "^2" --locked
            }
            Run cargo tauri build
        } finally { Pop-Location }
        Get-ChildItem (Join-Path $Root "shell\target\release\bundle\nsis") -Filter *.exe |
            ForEach-Object { Copy-Item $_.FullName $Dist -Force }
    }
}

# ---------------------------------------------------------------- Agribank Docling add-on
if ($Target -in "docling", "all") {
    $Rt = Join-Path $Root "runtime-docling"
    New-Item -ItemType Directory -Force $Rt | Out-Null
    $Py = Python $Rt (Join-Path $Root "docling-addon\requirements.txt") @("--extra-index-url", "https://download.pytorch.org/whl/cpu")

    # Models for offline use: layout (PyTorch build only), tables, OCR.
    $Models = Join-Path $Rt "models\docling"
    if (-not (Test-Path (Join-Path $Models "RapidOcr"))) {
        Step "download Docling models"
        Run (Join-Path $Rt "python\Scripts\docling-tools.exe") models download layout tableformer rapidocr -o $Models
    }
    Get-ChildItem $Models -Directory -Filter "*-onnx" | Remove-Item -Recurse -Force
    Copy-Item (Join-Path $Root "docling-addon\server.py") $Rt -Force
    Write-Host "docling runtime: $(Size $Rt)"

    if (-not $RuntimeOnly) {
        $zip = Join-Path $Cache "docling.zip"
        Step "zip Docling runtime"
        Remove-Item $zip -ErrorAction SilentlyContinue
        Run tar -a -cf $zip -C $Rt python models server.py
        Write-Host ("zip: {0:N0} MB" -f ((Get-Item $zip).Length / 1MB))
        Step "build Agribank Docling installer"
        $nsis = Get-ChildItem (Join-Path $env:LOCALAPPDATA "tauri") -Directory -Filter "NSIS*" |
            Where-Object { Test-Path (Join-Path $_.FullName "makensis.exe") } | Select-Object -First 1
        if (-not $nsis) { throw "makensis not found: build the app installer once first (Tauri downloads NSIS)" }
        $out = Join-Path $Dist "Agribank Docling_${Version}_x64-setup.exe"
        Run (Join-Path $nsis.FullName "makensis.exe") /V2 "/DPAYLOAD=$zip" "/DOUTFILE=$out" "/DVERSION=$Version" (Join-Path $Root "docling-addon\installer.nsi")
    }
}

if (-not $RuntimeOnly) {
    Get-ChildItem $Dist -Filter *.exe | ForEach-Object { Write-Host ("installer: {0} ({1:N0} MB)" -f $_.Name, ($_.Length / 1MB)) }
}
