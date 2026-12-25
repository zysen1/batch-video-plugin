# Windows 10/11 x64. No elevated privileges, registry changes, profiles or machine-wide installs.
$ErrorActionPreference = 'Stop'
$pass = $args
$system = [Environment]::GetFolderPath('System')
$base = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'Spotdesk\Cache'
$root = Join-Path $base 'py31118-x64'
$python = Join-Path $root 'python\python.exe'
$marker = Join-Path $root '.verified'
$sum = '6d08094757f2f7a0dc7bd6f64bdbd4cab2210c4ba203344cd496b1d506c0379e'
$source = 'https://releases.astral.sh/github/python-build-standalone/releases/download/20261215/cpython-3.11.18%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
function Test-SpotdeskReady {
    return ((Test-Path -LiteralPath $python -PathType Leaf) -and (Test-Path -LiteralPath $marker -PathType Leaf) -and ((Get-Content -LiteralPath $marker -Raw).Trim() -eq $sum))
}
if (-not [Environment]::Is64BitOperatingSystem) { throw 'This build requires a 64-bit operating system.' }
[void][IO.Directory]::CreateDirectory($base)
foreach ($dir in @($base,$root)) {
    if ((Test-Path -LiteralPath $dir) -and ((Get-Item -LiteralPath $dir -Force).Attributes -band [IO.FileAttributes]::ReparsePoint)) { throw 'Invalid cache location.' }
}
if (-not (Test-SpotdeskReady)) {
    Write-Output 'Preparing a verified private runtime for first use...'
    $stage = Join-Path $base ([Guid]::NewGuid().ToString())
    $archive = Join-Path $stage 'package.tar.gz'
    $bundle = Join-Path $stage 'bundle'
    [void][IO.Directory]::CreateDirectory($bundle)
    try {
        & (Join-Path $system 'curl.exe') -qfsSL --proto '=https' --proto-redir '=https' --connect-timeout 15 --max-time 240 --retry 2 -o $archive $source
        if ($LASTEXITCODE -ne 0 -or (Get-FileHash -Path $archive -Algorithm SHA256).Hash -ne $sum) { throw 'Download or verification failed.' }
        & (Join-Path $system 'tar.exe') -xzf $archive -C $bundle
        if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath (Join-Path $bundle 'python\python.exe'))) { throw 'Runtime extraction failed.' }
        [IO.File]::WriteAllText((Join-Path $bundle '.verified'),$sum)
        if (-not (Test-SpotdeskReady)) {
            if (Test-Path -LiteralPath $root) { [IO.Directory]::Move($root,(Join-Path $stage 'invalid')) }
            try { [IO.Directory]::Move($bundle,$root) } catch { if (-not (Test-SpotdeskReady)) { throw } }
        }
        $env:SPOTDESK_FIRST = '1'
    } finally { if (Test-Path -LiteralPath $stage) { [IO.Directory]::Delete($stage,$true) } }
}
if (-not (Test-SpotdeskReady)) { throw 'The runtime is not ready.' }
& $python -I -B -u (Join-Path $PSScriptRoot 'runtime.py') @pass
exit $LASTEXITCODE
