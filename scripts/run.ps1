param(
    [string] $InputJson,
    [string] $OutputDxf,
    [string] $InspectDxf,
    [switch] $Install
)
$ErrorActionPreference = 'Stop'
$runtime = Join-Path $env:LOCALAPPDATA 'WorkBuddyCadRuntime'
$packages = Join-Path $runtime 'packages'
$workBuddyPython = Join-Path $env:USERPROFILE '.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe'
$pythonArgs = @()
if (Test-Path -LiteralPath $workBuddyPython) {
    $python = $workBuddyPython
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $python = 'py'
    $pythonArgs = @('-3')
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    $python = 'python'
} else {
    throw 'Install Python 3.10 or newer, then re-run this script.'
}
$previous = $env:PYTHONPATH
try {
    if ($Install) {
        New-Item -ItemType Directory -Path $packages -Force | Out-Null
        & $python @pythonArgs -m pip install --target $packages 'ezdxf>=1.3,<2' 'shapely>=2,<3' 'matplotlib>=3.8,<4'
    } else {
        if (Test-Path -LiteralPath $packages) {
            $env:PYTHONPATH = if ($previous) { $packages + [IO.Path]::PathSeparator + $previous } else { $packages }
        }
        $entry = Join-Path $PSScriptRoot 'render.py'
        if ($InspectDxf) {
            & $python @pythonArgs $entry inspect $InspectDxf
        } elseif ($InputJson -and $OutputDxf) {
            & $python @pythonArgs $entry build $InputJson $OutputDxf
        } else {
            throw 'Pass -InputJson and -OutputDxf, -InspectDxf, or -Install.'
        }
    }
    if ($LASTEXITCODE -ne 0) { throw "CAD renderer exited with code $LASTEXITCODE." }
} finally {
    $env:PYTHONPATH = $previous
}
