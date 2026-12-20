# Register only the two interactive-user app tasks. Never modify Social Watch.
[CmdletBinding()]
param(
    [string] $PythonExe,
    [string] $NodeExe
)
$ErrorActionPreference = 'Stop'
$Root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$Backend = Join-Path $Root 'backend'
$Frontend = Join-Path $Root 'frontend'
if (-not $PythonExe) {
    foreach ($candidate in @(
        (Join-Path $Root '.venv\Scripts\python.exe'),
        (Join-Path $Backend '.venv\Scripts\python.exe')
    )) {
        if (Test-Path -LiteralPath $candidate -PathType Leaf) { $PythonExe = $candidate; break }
    }
}
if (-not $PythonExe) { throw 'Python virtual environment not found. Pass -PythonExe explicitly.' }
$PythonExe = (Resolve-Path -LiteralPath $PythonExe).Path
if (-not $NodeExe) { $NodeExe = (Get-Command node.exe -ErrorAction Stop).Source }
$NodeExe = (Resolve-Path -LiteralPath $NodeExe).Path
if (-not (Test-Path -LiteralPath (Join-Path $Frontend 'node_modules\vite\package.json'))) {
    throw 'Frontend dependencies missing. Run npm ci in frontend first.'
}
& $PythonExe -c "import uvicorn, fastapi, openai, PIL"
if ($LASTEXITCODE -ne 0) { throw 'Backend dependencies missing. Install backend/requirements.txt first.' }

$User = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$Principal = New-ScheduledTaskPrincipal -UserId $User -LogonType Interactive -RunLevel Limited
$Settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -RestartCount 3 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable

$Definitions = @(
    @{Name='CyberMiyako-Backend'; Exe=$PythonExe; Script='run_scheduled.py'; Dir=$Backend; Delay='PT10S'},
    @{Name='CyberMiyako-Frontend'; Exe=$NodeExe; Script='run_scheduled.mjs'; Dir=$Frontend; Delay='PT25S'}
)
# Do not replace running tasks or silently alter an unrelated task.
foreach ($def in $Definitions) {
    $Existing = Get-ScheduledTask -TaskName $def.Name -TaskPath '\' -ErrorAction SilentlyContinue
    if ($Existing -and $Existing.State -eq 'Running') {
        throw "Stop $($def.Name) before reinstalling."
    }
    if ($Existing -and $Existing.Description -ne 'CyberMiyako local application startup (I1)') {
        throw "Task $($def.Name) already exists and was not installed by I1."
    }
}
foreach ($def in $Definitions) {
    $Trigger = New-ScheduledTaskTrigger -AtLogOn -User $User
    $Trigger.Delay = $def.Delay
    $Action = New-ScheduledTaskAction -Execute $def.Exe -Argument $def.Script -WorkingDirectory $def.Dir
    Register-ScheduledTask -TaskName $def.Name -TaskPath '\' -Action $Action -Trigger $Trigger `
        -Principal $Principal -Settings $Settings -Description 'CyberMiyako local application startup (I1)' -Force | Out-Null
    Write-Host "Registered $($def.Name)"
}
Write-Host 'Tasks will start on the next user logon. Use manage_cybermiyako.ps1 -Action Start to start now.'
