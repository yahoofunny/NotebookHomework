param(
    [string]$Python,
    [string]$OutputDirectory = (Join-Path $PSScriptRoot 'dist')
)

$ErrorActionPreference = 'Stop'
if (-not $Python) {
    $environmentPython = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
    $Python = if (Test-Path -LiteralPath $environmentPython) { $environmentPython } else { 'python' }
}
$font = Join-Path $PSScriptRoot 'desktop_assets\Xiaolai-Regular.ttf'
$notice = Join-Path $PSScriptRoot 'desktop_assets\Xiaolai-OFL.txt'
foreach ($required in @($font, $notice)) {
    if (-not (Test-Path -LiteralPath $required -PathType Leaf)) {
        throw "Missing build input $required"
    }
}
$build = Join-Path ([System.IO.Path]::GetTempPath()) ('notebook-desktop-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $build | Out-Null
$env:PYTHONUTF8 = '1'
$env:MPLBACKEND = 'Agg'
$arguments = @(
    '-m', 'PyInstaller', '--onefile', '--windowed', '--noupx', '--name', 'NotebookHomework',
    '--distpath', $OutputDirectory, '--workpath', (Join-Path $build 'work'), '--specpath', $build,
    '--add-data', "$font;desktop_assets", '--add-data', "$notice;desktop_assets",
    '--exclude-module', 'build_notebook_font', '--exclude-module', 'render_notebook_homework',
    '--exclude-module', 'torch', '--exclude-module', 'torchvision', '--exclude-module', 'transformers',
    (Join-Path $PSScriptRoot 'scripts\desktop_notebook.py')
)
& $Python @arguments
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Get-Item -LiteralPath (Join-Path $OutputDirectory 'NotebookHomework.exe')
