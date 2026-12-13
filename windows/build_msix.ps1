# Build Astro Rig Monitor as an MSIX package (x64) for the Microsoft Store. Runs on Windows with the Windows SDK
# (GitHub's windows-latest has it). Uses build.ps1 -NoInstaller for the bundled Python, the monitor and armwin.
#
#   powershell -ExecutionPolicy Bypass -File windows\build_msix.ps1              # for the Store (unsigned: the
#                                                                                # Store signs it)
#   powershell -ExecutionPolicy Bypass -File windows\build_msix.ps1 -TestSign    # signed with a throwaway test
#                                                                                # certificate (.cer beside it)
# The identity defaults follow the publisher's other Store apps (Partner Center → Product identity); -Name must
# match the name Partner Center gives when "Astro Rig Monitor" is reserved. -TestSign signs with a throwaway
# certificate for that same Publisher, so a test install matches the Store copy.
#
# Result: windows\build\Astro-Rig-Monitor.msix (and Astro-Rig-Monitor-test.cer with -TestSign)
param(
    [string]$Name = "AstroImagingTools.AstroRigMonitor",
    [string]$Publisher = "CN=12002DEA-96D2-4923-89C1-DE1926B30977",
    [string]$PublisherDisplay = "Astro Imaging Tools",
    [string]$Build = "",
    [string]$PackageVersion = "",           # default VERSION.0 (the Store needs .0); test builds can count up
    [switch]$TestSign
)
$ErrorActionPreference = "Stop"
$Here = $PSScriptRoot
$Out = Join-Path $Here "build"

& (Join-Path $Here "build.ps1") -NoInstaller -Build $Build
$Stage = Join-Path $Out "stage"

# Entry programs that need no arguments (Windows starts startup tasks without them): copies of pythonw.exe that
# armwin._entry recognises by name, through a line in the bundled Python's .pth file.
$PyDir = Join-Path $Stage "python"
Copy-Item (Join-Path $PyDir "pythonw.exe") (Join-Path $PyDir "AstroRigMonitor.exe")
Copy-Item (Join-Path $PyDir "pythonw.exe") (Join-Path $PyDir "AstroRigMonitorBackground.exe")
Add-Content -Path (Join-Path $PyDir "Lib\site-packages\astro-rig-monitor.pth") -Value "import armwin._entry" -Encoding ascii

# The package's own files beside the app: manifest and pictures.
$Version = (Get-Content (Join-Path $Here "VERSION")).Trim()
if ($Version -notmatch '^\d+\.\d+\.\d+$') { throw "VERSION must be a.b.c, got $Version" }
if (-not $PackageVersion) { $PackageVersion = "$Version.0" }
$Manifest = (Get-Content -Raw (Join-Path $Here "msix\AppxManifest.xml")).
    Replace("@NAME@", $Name).Replace("@PUBLISHER@", $Publisher).
    Replace("@PUBLISHER_DISPLAY@", $PublisherDisplay).Replace("@VERSION@", $PackageVersion)
Set-Content -Path (Join-Path $Stage "AppxManifest.xml") -Value $Manifest -Encoding utf8
Copy-Item -Recurse -Force (Join-Path $Here "msix\Assets") (Join-Path $Stage "Assets")

$Kit = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin" -Recurse -Filter makeappx.exe |
    Where-Object { $_.FullName -match '\\x64\\' } | Sort-Object FullName -Descending | Select-Object -First 1
if (-not $Kit) { throw "makeappx.exe not found: install the Windows SDK" }
$Msix = Join-Path $Out "Astro-Rig-Monitor.msix"
& $Kit.FullName pack /o /d $Stage /p $Msix | Select-String -Pattern "^MakeAppx : (error|warning)|Package creation" | ForEach-Object { Write-Host $_ }
if ($LASTEXITCODE -ne 0) { throw "makeappx failed" }

if ($TestSign) {
    # A throwaway self-signed certificate whose subject matches the manifest's Publisher. Only for test installs:
    # the PC must trust Astro-Rig-Monitor-test.cer (Local Machine → Trusted People) to install it.
    $Cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $Publisher -CertStoreLocation Cert:\CurrentUser\My `
        -KeyUsage DigitalSignature -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")
    Export-Certificate -Cert $Cert -FilePath (Join-Path $Out "Astro-Rig-Monitor-test.cer") | Out-Null
    $Pfx = Join-Path $env:TEMP "arm-test.pfx"
    $Plain = [guid]::NewGuid().ToString()
    Export-PfxCertificate -Cert $Cert -FilePath $Pfx -Password (ConvertTo-SecureString -String $Plain -Force -AsPlainText) | Out-Null
    $SignTool = Join-Path $Kit.DirectoryName "signtool.exe"
    & $SignTool sign /fd SHA256 /f $Pfx /p $Plain $Msix
    if ($LASTEXITCODE -ne 0) { throw "signtool failed" }
    Remove-Item $Pfx
    Remove-Item "Cert:\CurrentUser\My\$($Cert.Thumbprint)"
}
$Hash = (Get-FileHash -Algorithm SHA256 $Msix).Hash.ToLower()
Write-Host "Built $Msix ($([math]::Round((Get-Item $Msix).Length / 1MB)) MB), version $PackageVersion, SHA-256 $Hash"
