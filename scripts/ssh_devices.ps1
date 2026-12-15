# Windows entry point. Use an existing interpreter without modifying PATH or installing software.
$ErrorActionPreference = 'Stop'
$toolArgs = $args
$entry = Join-Path $PSScriptRoot 'ssh_devices.py'
$candidates = @()
foreach ($name in @('python.exe', 'py.exe', 'python3.exe')) {
    $program = Get-Command -Name $name -CommandType Application -ErrorAction SilentlyContinue
    if ($program -and $program.Source -notmatch '\\Microsoft\\WindowsApps\\') {
        $candidates += $program.Source
    }
}
foreach ($relative in @(
    '.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe',
    '.dsh/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe'
)) {
    $candidate = Join-Path $HOME $relative
    if (Test-Path -LiteralPath $candidate -PathType Leaf) { $candidates += $candidate }
}

foreach ($exe in $candidates) {
    $prefix = @()
    if ([IO.Path]::GetFileName($exe) -eq 'py.exe') { $prefix = @('-3') }
    try {
        $ready = & $exe @prefix -I -B -c 'import sys; print(int(sys.version_info >= (3, 9)))' 2>$null
        if ($LASTEXITCODE -ne 0 -or $ready -ne '1') { continue }
    } catch { continue }
    # Run the requested operation exactly once, including on connection or import failures.
    & $exe @prefix -E -s -B -X utf8 $entry @toolArgs
    exit $LASTEXITCODE
}

Write-Output '{"ok":false,"error":"python_3_9_or_newer_required"}'
exit 1
