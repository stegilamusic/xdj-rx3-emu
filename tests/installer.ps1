<#
  installer.ps1 - the Windows installer: installs the first public version, updates it to the one just built, removes it.
  Only for GitHub's machines: on a computer in use it would replace, and then remove, the emulator installed there.
#>
$ErrorActionPreference = "Stop"
if (-not $env:GITHUB_ACTIONS) { throw "Only for GitHub's machines: here it would remove the emulator you have installed." }
$root = Split-Path $PSScriptRoot -Parent
$version = (Get-Content "$root\VERSION" -Raw).Trim()
$app = "$env:LOCALAPPDATA\Programs\XDJ-RX3 Emulator"
$link = "$env:APPDATA\Microsoft\Windows\Start Menu\Programs\XDJ-RX3 Emulator.lnk"

function Invoke-Quiet([string]$exe) {
  $log = "$env:RUNNER_TEMP\setup.log"; Remove-Item $log -ErrorAction SilentlyContinue
  $p = Start-Process $exe "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART `"/LOG=$log`"" -PassThru; $null = $p.Handle
  if (-not $p.WaitForExit(600000)) { $p.Kill(); throw "$exe did not finish" }
  if ($p.ExitCode) { throw "$exe ended with $($p.ExitCode)" }
  $wrong = Select-String -Path $log -Pattern "exception|runtime error|could not call" -ErrorAction SilentlyContinue       # its own code can fail without a word
  if ($wrong) { throw "$exe says: $($wrong[0].Line)" }
}
# 2 after a restart, 4 no virtualization, 8 it is missing (see wsl.ps1)
function Get-Wsl { powershell -NoProfile -ExecutionPolicy Bypass -File "$root\windows\wsl.ps1" -Check | Out-Null; $LASTEXITCODE }
function Get-Entry { @(Get-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*" | Where-Object { $_.PSObject.Properties["DisplayName"] -and $_.DisplayName -like "XDJ-RX3 Emulator*" }) }
function Assert-That([bool]$ok, [string]$what) { if (-not $ok) { throw "Not so: $what" }; "ok  $what" }

gh release download v1.0.0 --repo $env:GITHUB_REPOSITORY --pattern "*windows-x64.exe" --dir "$env:RUNNER_TEMP\old"
if ($LASTEXITCODE) { throw "1.0.0 could not be downloaded" }
Invoke-Quiet (Get-ChildItem "$env:RUNNER_TEMP\old\*.exe").FullName
Assert-That ((Get-Content "$app\engine.id" -Raw) -like "1.0.0-*") "1.0.0 is installed"

# These machines have the WSL that is part of Windows. Without its kernel it is not enough for the emulator, and setup has to put in Microsoft's package
$kernel = "$env:SystemRoot\System32\lxss\tools\kernel"
"WSL before: $(Get-Wsl), its kernel: $(Test-Path $kernel)"
if (Test-Path $kernel) { Rename-Item $kernel "kernel.aside" }
Assert-That ((Get-Wsl) -band 8) "wsl.ps1 finds that WSL is missing"

# this is PowerShell 7, and setup inherits its module path: wsl.ps1 has to work all the same
Invoke-Quiet "$root\dist\XDJ-RX3-Emulator-$version-windows-x64.exe"
Select-String -Path "$env:RUNNER_TEMP\setup.log" -Pattern "wsl" | ForEach-Object { "    " + $_.Line }
foreach ($f in Get-ChildItem "$root\build\windows" -File) { Assert-That ((Get-FileHash $f.FullName).Hash -eq (Get-FileHash "$app\$($f.Name)").Hash) "$($f.Name) is the one just built" }
# setup runs as administrator here, so it puts WSL in by itself, without a question; whether it runs is for a computer that can be restarted
Assert-That (Test-Path "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Lxss\MSI") "WSL is installed"
Assert-That ((Get-WindowsOptionalFeature -Online -FeatureName VirtualMachinePlatform).State -in "Enabled", "EnablePending") "the virtual machine platform is on"
$now = Get-Wsl
Assert-That (($now -band 9) -eq 0) "wsl.ps1 finds nothing missing ($now)"
$entry = Get-Entry
Assert-That ($entry.Count -eq 1 -and $entry[0].DisplayVersion -eq $version) "Windows lists it once, as $version"
Assert-That (Test-Path $link) "it is in the Start menu"

Invoke-Quiet "$app\unins000.exe"
for ($i = 0; $i -lt 60 -and ((Test-Path "$app\unins000.exe") -or (Get-Entry).Count); $i++) { Start-Sleep -Milliseconds 500 }       # it goes on from a copy of itself
Assert-That (-not (Test-Path $app) -and -not (Test-Path $link) -and (Get-Entry).Count -eq 0) "nothing is left after uninstalling"
exit 0      # and not what wsl.ps1 answered last
