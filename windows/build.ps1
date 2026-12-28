<#
  build.ps1 - builds the Windows program and its installer.

  windows\build.ps1 -Engine engine-amd64.tar.gz -Id <id>      into build\windows: the program, its helpers, the engine
  windows\build.ps1 ... -Installer                            and dist\XDJ-RX3-Emulator-<version>-windows-x64.exe

  Needs Visual Studio 2022 or its Build Tools (C#), MinGW-w64 g++ (the sound helper), Python with Pillow (icons) and, for the
  installer, Inno Setup 6. The two WebView2 libraries come from NuGet, the WSL package from Microsoft's GitHub.
#>
param([string]$Engine = "", [string]$Id = "", [switch]$Installer)
$ErrorActionPreference = "Stop"; $ProgressPreference = "SilentlyContinue"      # its bar makes a download many times slower
$root = Split-Path $PSScriptRoot -Parent
$out = Join-Path $root "build\windows"
$version = (Get-Content "$root\VERSION" -Raw).Trim()
New-Item -ItemType Directory -Force $out, "$root\dist" | Out-Null
function Assert-Ok([string]$what) { if ($LASTEXITCODE -ne 0) { throw "$what failed ($LASTEXITCODE)" } }

# --- icons
& python "$root\tools\make-icons.py" "$root\build\icons"; Assert-Ok "make-icons.py"

# --- WebView2, pinned
$sdk = "$root\build\webview2"
if (-not (Test-Path "$sdk\lib")) {
  Invoke-WebRequest "https://www.nuget.org/api/v2/package/Microsoft.Web.WebView2/1.0.2903.40" -OutFile "$root\build\webview2.zip" -UseBasicParsing
  Expand-Archive "$root\build\webview2.zip" $sdk -Force
}
$core = Get-ChildItem "$sdk\lib" -Recurse -Filter "Microsoft.Web.WebView2.Core.dll" | Where-Object { $_.Directory.Name -match "^net4" } | Select-Object -First 1
Copy-Item $core.FullName "$out\Microsoft.Web.WebView2.Core.dll" -Force
Copy-Item "$sdk\runtimes\win-x64\native\WebView2Loader.dll" $out -Force
Copy-Item "$sdk\LICENSE.txt" "$out\WebView2-LICENSE.txt" -Force

# --- the program
$vswhere = "${env:ProgramFiles(x86)}\Microsoft Visual Studio\Installer\vswhere.exe"
$csc = & $vswhere -latest -products * -find "MSBuild\Current\Bin\Roslyn\csc.exe" | Select-Object -First 1
if (-not $csc) { throw "Visual Studio's C# compiler (csc.exe) was not found." }
$source = (Get-Content "$PSScriptRoot\app.cs" -Raw -Encoding UTF8) -replace 'AssemblyVersion\("[^"]*"\)', "AssemblyVersion(`"$version.0`")"
[IO.File]::WriteAllText("$root\build\app.cs", $source, (New-Object Text.UTF8Encoding $true))
& $csc /nologo /target:winexe /platform:x64 /optimize+ /deterministic+ /utf8output /codepage:65001 /langversion:latest "/out:$out\XDJ-RX3 Emulator.exe" "/win32manifest:$PSScriptRoot\app.manifest" `
  "/win32icon:$root\build\icons\app.ico" "/resource:$root\build\icons\app.ico,app.ico" "/resource:$PSScriptRoot\start.html,start.html" "/resource:$root\bridge\icon.svg,icon.svg" `
  "/reference:$out\Microsoft.Web.WebView2.Core.dll" /reference:System.Net.Http.dll /reference:System.Web.Extensions.dll /reference:System.Windows.Forms.dll /reference:System.Drawing.dll "$root\build\app.cs"
Assert-Ok "csc"

# --- the sound helper
$gpp = (Get-Command g++.exe -ErrorAction SilentlyContinue).Source
if (-not $gpp) { $gpp = @("C:\msys64\ucrt64\bin\g++.exe", "C:\msys64\mingw64\bin\g++.exe", "C:\mingw64\bin\g++.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if (-not $gpp) { throw "g++ (MinGW-w64) was not found." }
$path = $env:PATH; $env:PATH = "$(Split-Path $gpp);$path"
& $gpp -O2 -static -std=c++17 -s -o "$out\rx3-sound.exe" "$PSScriptRoot\rx3-sound.cpp" -lole32 -luuid -lavrt -lws2_32 -lksuser; $code = $LASTEXITCODE
$env:PATH = $path; $global:LASTEXITCODE = $code; Assert-Ok "g++"

Copy-Item "$PSScriptRoot\pc-drives.ps1", "$root\LICENSE", "$root\NOTICE" $out -Force
if ($Engine) { Copy-Item $Engine "$out\engine.tar.gz" -Force; [IO.File]::WriteAllText("$out\engine.id", $Id) }

if ($Installer) {
  if (-not (Test-Path "$out\engine.tar.gz")) { throw "The installer needs the engine (-Engine, -Id)." }
  # Windows Subsystem for Linux, pinned, for the computers without it
  $wsl = "$root\build\wsl.msi"; $hash = "2313EFC5873E3F8552F42E77F950FABD913C0289078FA89D2100F3421A525EAA"
  if (-not (Test-Path $wsl) -or (Get-FileHash $wsl).Hash -ne $hash) { Invoke-WebRequest "https://github.com/microsoft/WSL/releases/download/3.0.5/wsl.3.0.5.0.x64.msi" -OutFile $wsl -UseBasicParsing }
  if ((Get-FileHash $wsl).Hash -ne $hash) { throw "The WSL package is not the expected one." }
  $iscc = @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
  if (-not $iscc) { throw "Inno Setup 6 was not found." }
  & $iscc /Qp "/DVersion=$version" "$PSScriptRoot\installer.iss"; Assert-Ok "Inno Setup"
}
Get-ChildItem $out, "$root\dist" -File | Select-Object Length, FullName | Format-Table -AutoSize | Out-String -Width 200
