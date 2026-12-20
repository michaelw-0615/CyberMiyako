[CmdletBinding()]
param([ValidateSet('Start','Stop','Restart','Status','Uninstall')][string] $Action = 'Status')
$ErrorActionPreference = 'Stop'
$Names = @('CyberMiyako-Backend', 'CyberMiyako-Frontend')
$Tasks = foreach ($Name in $Names) {
    $Task = Get-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction SilentlyContinue
    if ($Task -and $Task.Description -ne 'CyberMiyako local application startup (I1)') {
        throw "Task $Name is not managed by I1."
    }
    if ($Task) { $Task }
}
if ($Action -in @('Start','Restart') -and @($Tasks).Count -ne 2) {
    throw 'Install both startup tasks first.'
}
if ($Action -in @('Stop','Restart','Uninstall')) {
    foreach ($Task in @($Tasks)) {
        if ($Task.State -eq 'Running') { Stop-ScheduledTask -InputObject $Task }
    }
    if ($Action -eq 'Uninstall') {
        foreach ($Task in @($Tasks)) { Unregister-ScheduledTask -InputObject $Task -Confirm:$false }
        Write-Host 'Startup tasks removed. Social Watch was not changed.'
        return
    }
    Start-Sleep -Seconds 2
}
if ($Action -in @('Start','Restart')) {
    # Never kill unknown listeners; existing manual processes must be stopped by user.
    foreach ($i in 0..1) {
        $Task = Get-ScheduledTask -TaskName $Names[$i] -TaskPath '\'
        $Port = @(8000,5173)[$i]
        if ($Task.State -ne 'Running' -and (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) {
            throw "Port $Port already has a listener. Stop the existing manual server before starting tasks."
        }
    }
    foreach ($Name in $Names) {
        $Task = Get-ScheduledTask -TaskName $Name -TaskPath '\'
        if ($Task.State -ne 'Running') { Start-ScheduledTask -InputObject $Task }
    }
    Start-Sleep -Seconds 3
}
foreach ($Name in $Names) {
    $Task = Get-ScheduledTask -TaskName $Name -TaskPath '\' -ErrorAction SilentlyContinue
    if ($Task) { Write-Host "$Name : $($Task.State)" }
    else { Write-Host "$Name : Not installed" }
}
foreach ($Url in @('http://127.0.0.1:8000/api/health','http://127.0.0.1:5173/')) {
    try {
        $Response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
        Write-Host "$Url : HTTP $($Response.StatusCode)"
    } catch { Write-Host "$Url : Not ready" }
}
