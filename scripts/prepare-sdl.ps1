[CmdletBinding()]
param([Parameter(Mandatory)][string]$Python)

$ErrorActionPreference = 'Stop'
$pygameDirectory = & $Python -c "from importlib.util import find_spec; print(*find_spec('pygame').submodule_search_locations)"
if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath (Join-Path $pygameDirectory 'SDL2.dll'))) {
    throw 'The Windows x64 Pygame wheel is required to prepare SDL.'
}

$packages = @(
    @{
        Url = 'https://github.com/libsdl-org/SDL/releases/download/release-3.4.22/SDL3-3.4.22-win32-x64.zip'
        Sha256 = '274A51D063F1E66DC4A529AF80E52E5F9DE382BE3F045B84F0560D76B277F417'
        Dll = 'SDL3.dll'
        License = 'SDL3-LICENSE.txt'
    },
    @{
        Url = 'https://github.com/libsdl-org/sdl2-compat/releases/download/release-2.32.72/sdl2-compat-2.32.72-win32-x64.zip'
        Sha256 = 'A4604AB9F13CDF5EB10EEEBE2EA44CCD3098557902425008238B744B6A60E31D'
        Dll = 'SDL2.dll'
        License = 'sdl2-compat-LICENSE.txt'
    }
)

$cache = Join-Path (Split-Path -Parent $pygameDirectory) 'inputweave-sdl'
New-Item -ItemType Directory -Path $cache -Force | Out-Null
foreach ($package in $packages) {
    $archive = Join-Path $cache ([IO.Path]::GetFileName($package.Url))
    if (-not (Test-Path -LiteralPath $archive)) {
        Invoke-WebRequest -Uri $package.Url -OutFile $archive
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $package.Sha256) {
        throw "SDL archive checksum mismatch: $archive"
    }
    $extracted = Join-Path $cache $package.Dll.Replace('.', '-')
    Expand-Archive -LiteralPath $archive -DestinationPath $extracted -Force
    $dll = @(Get-ChildItem -LiteralPath $extracted -Filter $package.Dll -File -Recurse)
    $license = @(Get-ChildItem -LiteralPath $extracted -Filter 'LICENSE.txt' -File -Recurse)
    if ($dll.Count -ne 1 -or $license.Count -ne 1) {
        throw "Unexpected layout for $archive"
    }
    Copy-Item -LiteralPath $license[0].FullName -Destination (Join-Path $pygameDirectory $package.License) -Force
    Copy-Item -LiteralPath $dll[0].FullName -Destination (Join-Path $pygameDirectory $package.Dll) -Force
}

& $Python -c "import pygame; assert pygame.get_sdl_version() == (2, 32, 72), pygame.get_sdl_version(); from pygame._sdl2 import controller"
if ($LASTEXITCODE -ne 0) { throw 'Pygame could not load the bundled SDL compatibility runtime.' }
