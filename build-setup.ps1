[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path -LiteralPath $PSScriptRoot).Path
$Tools = Join-Path $ProjectRoot '.venv\setup-tools'
$NsisVersion = '3.11'
$NsisHash = 'C7D27F780DDB6CFFB4730138CD1591E841F4B7EDB155856901CDF5F214394FA1'
$NsisArchive = Join-Path $Tools "nsis-$NsisVersion.zip"
$Compiler = Join-Path $Tools "nsis-$NsisVersion\Bin\makensis.exe"

& (Join-Path $ProjectRoot 'build-portable.ps1') -StageOnly
$Python = Join-Path $ProjectRoot '.venv\Scripts\python.exe'
$Version = & $Python -c 'import sys,tomllib; print(tomllib.load(open(sys.argv[1],"rb"))["project"]["version"])' (Join-Path $ProjectRoot 'pyproject.toml')
if ($LASTEXITCODE -ne 0 -or $Version -cnotmatch '^\d+\.\d+\.\d+$') {
    throw 'Could not read the app version from pyproject.toml.'
}

New-Item -ItemType Directory -Path $Tools -Force | Out-Null
if (-not (Test-Path -LiteralPath $NsisArchive)) {
    $Download = "$NsisArchive.download"
    Invoke-WebRequest -UseBasicParsing -Uri "https://distfiles.macports.org/nsis/nsis-$NsisVersion.zip" -OutFile $Download
    if ((Get-FileHash -LiteralPath $Download).Hash -cne $NsisHash) {
        Remove-Item -LiteralPath $Download
        throw 'The downloaded NSIS archive did not match its SHA-256 checksum.'
    }
    Move-Item -LiteralPath $Download -Destination $NsisArchive
}
if ((Get-FileHash -LiteralPath $NsisArchive).Hash -cne $NsisHash) {
    throw 'The cached NSIS archive did not match its SHA-256 checksum.'
}
Expand-Archive -LiteralPath $NsisArchive -DestinationPath $Tools -Force

$Output = Join-Path $ProjectRoot "build\InputWeave-Setup-v$Version.exe"
$Executable = Join-Path $ProjectRoot 'build\single-exe-stage\InputWeave.exe'
$Icon = Join-Path $ProjectRoot 'resources\inputweave.ico'
$Installer = Join-Path $ProjectRoot 'installer\InputWeave.nsi'
& $Compiler /V3 /WX /INPUTCHARSET UTF8 "/DAPP_VERSION=$Version" "/DAPP_BINARY=$Executable" "/DAPP_ICON=$Icon" "/DSETUP_OUTPUT=$Output" $Installer
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Output -PathType Leaf)) {
    throw 'NSIS did not create the InputWeave setup.'
}
Write-Host "Release setup: $Output"
