<#
  wsl.ps1 - Windows Subsystem for Linux, for the installer: is it there, and putting it in.

  wsl.ps1 -Check            as an ordinary user. A sum: 2 it works after a restart, 4 virtualization is turned off, 8 it is missing; 0 all is well
                            (1 is what PowerShell answers when it may not run this file)
  wsl.ps1 -Msi wsl.msi      as administrator: installs Microsoft's package and turns on the parts of Windows it needs.
                            0 it works, 2 after a restart, 100 it could not be installed: the reason is in wsl.msi.txt

  What has to be there is what WSL itself looks for (WslInstall.cpp and wslutil.cpp in github.com/microsoft/WSL). "wsl --install" would do the same,
  but it downloads the package, and the wsl.exe of a Windows 10 without updates does not know that option.
#>
param([switch]$Check, [string]$Msi)
$ErrorActionPreference = "Stop"
# Only the modules of this Windows PowerShell: started from PowerShell 7 it would find that one's first, and they do not load here
$env:PSModulePath = "$PSHOME\Modules"

# The installer is a 32-bit program, and what it starts can be too: from there dism.exe does not work and the registry is another one
if ([Environment]::Is64BitOperatingSystem -and -not [Environment]::Is64BitProcess) {
  $same = if ($Check) { @("-Check") } else { @("-Msi", $Msi) }
  & "$env:SystemRoot\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File $PSCommandPath $same
  exit $LASTEXITCODE
}

$system = "$env:SystemRoot\System32"
$build = [int](Get-ItemProperty "HKLM:\SOFTWARE\Microsoft\Windows NT\CurrentVersion").CurrentBuildNumber
$features = @("VirtualMachinePlatform"); if ($build -lt 22000) { $features += "Microsoft-Windows-Subsystem-Linux" }
# This key disappears by itself when Windows restarts. The program looks at it too (app.cs)
$restart = "SOFTWARE\XDJ-RX3 Emulator restart"

function Test-Service([string]$name) { Test-Path "HKLM:\SYSTEM\CurrentControlSet\Services\$name" }
function Test-Feature([string]$name) { (Get-CimInstance Win32_OptionalFeature -Filter "Name='$name'").InstallState -eq 1 }
# Microsoft's package, or the WSL that was part of Windows 10, if it has its kernel
function Test-Program { (Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Lxss\MSI") -or ((Test-Service LxssManager) -and (Test-Path "$system\lxss\tools\kernel")) }
# The services come with the restart after the feature has been turned on
function Test-Machine {
  $services = @("HNS", "vmcompute"); if ($build -ge 22621) { $services += "vfpext" }; if ($build -lt 22000) { $services += "LxssManager" }
  -not ($services | Where-Object { -not (Test-Service $_) }) -and -not ($features | Where-Object { -not (Test-Feature $_) })
}

if ($Check) {
  $answer = 0
  try {
    if (Test-Path "HKLM:\$restart") { $answer = 2 } elseif (-not ((Test-Program) -and (Test-Machine))) { $answer = 8 }
    # with the hypervisor running, the processor says that virtualization is taken
    if (-not (Get-CimInstance Win32_ComputerSystem).HypervisorPresent -and (Get-CimInstance Win32_Processor).VirtualizationFirmwareEnabled -contains $false) { $answer += 4 }
  } catch { }                                                        # Windows does not say: the program will find out when it starts
  exit $answer
}

try {
  $wait = $false
  if (-not (Test-Program)) {
    $held = [IO.File]::Open($Msi, "Open", "Read", "Read")            # from the check to the end nobody can change it
    $signature = Get-AuthenticodeSignature -LiteralPath $Msi
    if ($signature.Status -ne "Valid" -or $signature.SignerCertificate.Subject -notmatch "(^|, )O=Microsoft Corporation(,|$)") { throw "The WSL package is damaged, or it is not Microsoft's ($($signature.Status))." }
    for ($i = 0; ; $i++) {
      $p = Start-Process "$system\msiexec.exe" "/i `"$Msi`" /qn /norestart REBOOT=ReallySuppress" -PassThru -Wait
      if ($p.ExitCode -ne 1618 -or $i -ge 30) { break }              # Windows is installing something else: its turn first
      Start-Sleep 5
    }
    $held.Close()
    if ($p.ExitCode -notin 0, 3010, 1641) { throw "Windows Installer: $($p.ExitCode)." }
    $wait = $p.ExitCode -ne 0
  }
  foreach ($name in $features) {
    if (Test-Feature $name) { continue }
    & "$system\dism.exe" /online /enable-feature "/featurename:$name" /all /norestart /quiet
    if ($LASTEXITCODE -notin 0, 3010) { throw "$name`: $LASTEXITCODE." }
    $wait = $wait -or $LASTEXITCODE -eq 3010
  }
  if (-not ($wait -or -not (Test-Machine))) { exit 0 }
  [void][Microsoft.Win32.Registry]::LocalMachine.CreateSubKey($restart, $true, [Microsoft.Win32.RegistryOptions]::Volatile)
  exit 2
} catch {
  [IO.File]::WriteAllText("$Msi.txt", $_.Exception.Message)
  exit 100
}
