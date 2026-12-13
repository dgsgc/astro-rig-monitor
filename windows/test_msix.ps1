# CI: install the test-signed MSIX, start its background monitor the way Windows does, check the setup page answers
# and the files land in the package's own folder, stop it through the stop event, uninstall. Needs admin (to trust
# the throwaway certificate), which GitHub's runners have. Never run it on a PC you use: it changes the certificate
# store. Read-only to rigs: there are none here.
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Out  = Join-Path $PSScriptRoot "build"
$Msix = Join-Path $Out "Astro-Rig-Monitor.msix"
$Cer  = Join-Path $Out "Astro-Rig-Monitor-test.cer"

function Wait-For($Url, $Text, $Seconds = 60) {
    for ($i = 0; $i -lt $Seconds; $i++) {
        try {
            $r = Invoke-WebRequest -UseBasicParsing -Uri $Url -TimeoutSec 3
            if ($r.Content -match [regex]::Escape($Text)) { return $true }
        } catch {}
        Start-Sleep 1
    }
    return $false
}

Write-Host "== trust the test certificate and install"
Import-Certificate -FilePath $Cer -CertStoreLocation Cert:\LocalMachine\TrustedPeople | Out-Null
Add-AppxPackage -Path $Msix
$Pkg = Get-AppxPackage -Name "AstroImagingTools.AstroRigMonitor"
if (-not $Pkg) { throw "not installed" }
Write-Host "installed $($Pkg.PackageFullName)"
$Data = Join-Path $env:LOCALAPPDATA "Packages\$($Pkg.PackageFamilyName)\LocalCache\Local\Astro Rig Monitor"
(Get-AppxPackageManifest $Pkg).Package.Applications.Application | ForEach-Object { Write-Host "app: $($_.Id)" }

Write-Host "== firewall rules that came with it"
Get-NetFirewallRule -PolicyStore ActiveStore -ErrorAction SilentlyContinue |
    Where-Object { $_.DisplayName -like "*Astro Rig Monitor*" -or $_.Owner } |
    Select-Object -First 10 DisplayName, Direction, Profile | Format-Table | Out-String | Write-Host

Write-Host "== start the background monitor as its startup task would"
$Started = $false
try {
    Invoke-CommandInDesktopPackage -PackageFamilyName $Pkg.PackageFamilyName -AppId "AstroRigMonitor" `
        -Command (Join-Path $Pkg.InstallLocation "python\AstroRigMonitorBackground.exe")
    $Started = Wait-For "http://127.0.0.1:8080/setup/api/state" "{" 60
} catch { Write-Host "Invoke-CommandInDesktopPackage: $_" }
if (-not $Started) {
    Write-Host "trying through the shell"
    Start-Process "shell:AppsFolder\$($Pkg.PackageFamilyName)!AstroRigMonitor"
    $Started = Wait-For "http://127.0.0.1:8080/setup/api/state" "{" 60
}
if (-not $Started) {
    if (Test-Path "$Data\console.log") { Get-Content "$Data\console.log" -Tail 40 }
    throw "the packaged monitor's setup page never answered"
}
Write-Host "setup page answers"
if (-not (Test-Path (Join-Path $Data "console.log"))) {
    Get-ChildItem -Recurse (Join-Path $env:LOCALAPPDATA "Packages\$($Pkg.PackageFamilyName)") | Select-Object -First 30 FullName | Out-String | Write-Host
    throw "no console.log in ${Data}: the Store copy isn't using its own folder"
}
if (Test-Path (Join-Path $env:LOCALAPPDATA "Astro Rig Monitor\console.log")) { throw "the Store copy wrote into the download version's folder" }
Write-Host "files in the package's own folder"

Write-Host "== stop it through the stop event"
[System.Threading.EventWaitHandle]::OpenExisting("Local\AstroRigMonitorStop").Set() | Out-Null
$Gone = $false
for ($i = 0; $i -lt 20; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -Uri "http://127.0.0.1:8080/setup/api/state" -TimeoutSec 2 | Out-Null } catch { $Gone = $true; break }
    Start-Sleep 1
}
if (-not $Gone) { throw "still answering after the stop event" }
Write-Host "stopped, with the monitor"

Write-Host "== uninstall"
Remove-AppxPackage -Package $Pkg.PackageFullName
if (Get-AppxPackage -Name "AstroImagingTools.AstroRigMonitor") { throw "still installed" }
if (Test-Path $Data) { throw "its folder is still there after uninstalling" }
Write-Host "MSIX test passed"
