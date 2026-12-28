<#
  pc-drives.ps1 - the PC's USB drives, for the emulator. Started by the program (app.cs).

  WSL does not see the drives connected after it has started. This helper runs on Windows, looks at which USB drives there are and,
  when one is inserted into the console, attaches it to the engine with drvfs, the same file system WSL uses for C:. The engine sees it
  in /pc/<letter>. When it is ejected from the console it is detached, so that Windows can remove it. It ends with the program.

  It only talks to the engine, on 127.0.0.1 (POST /api/pc/sync), with the secret in RX3_PC_TOKEN.
#>
param([int]$Port = 4480, [int]$ParentId = 0, [string]$Distro = "xdj-rx3-emulator", [string]$Dir = "/pc", [string]$Token = $env:RX3_PC_TOKEN)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
# Only the modules of this Windows PowerShell: started from PowerShell 7 it would find that one's first, and they do not load here
$env:PSModulePath = "$PSHOME\Modules"
$env:WSL_UTF8 = "1"
$url = "http://127.0.0.1:$Port/api/pc/sync"

function Invoke-Engine([string]$cmd) {
  # "" if it went well, the message if not
  $ErrorActionPreference = "Continue"
  $out = & wsl.exe -d $Distro -u root -- sh -c $cmd 2>&1 | Out-String
  if ($LASTEXITCODE -eq 0) { return "" }
  $out = ($out -replace "`0", "").Trim()
  if ($out) { return $out } else { return "code $LASTEXITCODE" }
}
function Mount-Drive([string]$l) {
  $p = "$Dir/$($l.ToLower())"
  Invoke-Engine "grep -q ' $p ' /proc/mounts || { mkdir -p $p && mount -t drvfs ${l}: $p; }"
}
function Dismount-Drive([string]$l) {
  $p = "$Dir/$($l.ToLower())"
  Invoke-Engine "while grep -q ' $p ' /proc/mounts; do umount $p 2>/dev/null || umount -l $p || exit 1; done; rmdir $p 2>/dev/null; true"
}
function Get-Mark {
  # worked out every time round, so it must be cheap: it changes when a drive arrives, goes away or is formatted
  ([IO.DriveInfo]::GetDrives() | ForEach-Object { if ($_.IsReady) { "$($_.Name)$($_.VolumeLabel)|$($_.TotalSize)" } }) -join ";"
}
function Get-UsbDrives {
  $usb = @{}
  foreach ($d in Get-Disk | Where-Object { "$($_.BusType)" -in "USB", "SD", "MMC", "1394" }) {
    foreach ($p in Get-Partition -DiskNumber $d.Number -ErrorAction SilentlyContinue) {
      if ("$($p.DriveLetter)" -match "^[A-Z]$") { $usb["$($p.DriveLetter)"] = $d.FriendlyName }
    }
  }
  foreach ($v in Get-CimInstance Win32_LogicalDisk | Where-Object { $_.Size -and ($_.DriveType -eq 2 -or $usb.ContainsKey($_.DeviceID.Substring(0, 1))) }) {
    $l = $v.DeviceID.Substring(0, 1)
    $label = if ($v.VolumeName) { $v.VolumeName } else { $usb[$l] }
    @{ letter = $l; label = "$label"; fs = "$($v.FileSystem)"; size = [long]$v.Size; free = [long]$v.FreeSpace; serial = "$($v.VolumeSerialNumber)" }
  }
}

$mounted = @{}; $errors = @{}; $mark = $null; $drives = @(); $lost = 0
try {
  # the engine may be waiting for the firmware (first start): while the program is open, keep trying
  while (-not $ParentId -and $lost -lt 90 -or $ParentId -and (Get-Process -Id $ParentId -ErrorAction SilentlyContinue)) {
    try {
      $m = Get-Mark
      if ($m -ne $mark) { $drives = @(Get-UsbDrives); $mark = $m }
      foreach ($l in @($mounted.Keys)) {       # unplugged without ejecting it: the mount is left hanging
        if (@($drives | ForEach-Object { $_.letter }) -notcontains $l) { $null = Dismount-Drive $l; $mounted.Remove($l) }
      }
      $body = @{ token = $Token; drives = @($drives); mounted = @($mounted.Keys); errors = $errors } | ConvertTo-Json -Depth 4 -Compress
      $r = Invoke-RestMethod -Uri $url -Method Post -ContentType "application/json; charset=utf-8" -TimeoutSec 10 `
        -Body ([Text.Encoding]::UTF8.GetBytes($body))
      $lost = 0; $errors = @{}
      foreach ($l in $r.unmount) { $e = Dismount-Drive $l; if (-not $e) { $mounted.Remove($l) } }
      foreach ($l in $r.mount) { $e = Mount-Drive $l; if ($e) { $errors[$l] = $e } else { $mounted[$l] = $true } }
      if ($errors.Count) { Start-Sleep -Milliseconds 500 }
    } catch {
      if (++$lost -eq 3) { foreach ($l in @($mounted.Keys)) { if (-not (Dismount-Drive $l)) { $mounted.Remove($l) } } }
      Start-Sleep -Seconds 1
    }
  }
} finally {
  foreach ($l in @($mounted.Keys)) { $null = Dismount-Drive $l }
}
