# Fork (Nemy131/hairmesh): runs a live test in Blender 5.3.0 off the primary monitor, and kills it (by PID) if it
# shows up on the primary monitor. Usage: powershell -ExecutionPolicy Bypass -File tests/run_live.ps1 [-Test <file>] [-Log <file>]
param(
    [string]$Blender = 'C:\Program Files\Blender Foundation\Blender 5.3\blender.exe',
    [string]$Test = (Join-Path $PSScriptRoot 'bl_live_ownslide_test.py'),
    [string]$Log = (Join-Path $env:TEMP 'hm_ownslide_live.log'),
    [int]$TimeoutSec = 600
)
Add-Type -AssemblyName System.Windows.Forms
Add-Type @'
using System; using System.Runtime.InteropServices;
public static class HmWin { [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L, T, R, B; }
  [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r); }
'@
$args0 = @('--factory-startup', '--enable-event-simulate', '--window-geometry', '0', '3240', '1600', '900', '--python', "`"$Test`"")
$p = Start-Process -FilePath $Blender -ArgumentList $args0 -PassThru -RedirectStandardOutput $Log -RedirectStandardError "$Log.err"
$null = $p.Handle                                   # (else ExitCode stays empty: PowerShell drops the handle)
Write-Output "PID $($p.Id)"
$prim = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$checked = $false
$t0 = Get-Date; $killed = $false
while (-not $p.HasExited) {
    Start-Sleep -Milliseconds 500
    if (-not $checked) {
        $p.Refresh()
        $h = $p.MainWindowHandle
        if ($h -ne [IntPtr]::Zero) {
            $r = New-Object HmWin+RECT
            [void][HmWin]::GetWindowRect($h, [ref]$r)
            Write-Output "window $($r.L),$($r.T)-$($r.R),$($r.B) primary $($prim.X),$($prim.Y) $($prim.Width)x$($prim.Height)"
            $onPrimary = ($r.L -lt $prim.Right) -and ($r.R -gt $prim.Left) -and ($r.T -lt $prim.Bottom) -and ($r.B -gt $prim.Top)
            if ($onPrimary) { Write-Output "ON PRIMARY MONITOR: killing PID $($p.Id)"; $killed = $true; Stop-Process -Id $p.Id -Force; break }
            $checked = $true
        }
    }
    if (((Get-Date) - $t0).TotalSeconds -gt $TimeoutSec) { Write-Output "TIMEOUT: killing PID $($p.Id)"; $killed = $true; Stop-Process -Id $p.Id -Force; break }
}
$p.WaitForExit()
Write-Output "exit $($p.ExitCode)"
Get-Content $Log -Encoding UTF8 | Select-String '\[LIVE\]|Traceback|Error' | ForEach-Object { $_.Line }
# the caller's answer: killed (timeout, primary monitor), a FAIL, no SUMMARY or a failed Blender all fail
$text = Get-Content $Log -Encoding UTF8 -Raw
if ($killed -or $p.ExitCode -ne 0 -or $text -notmatch '\[LIVE\] SUMMARY' -or $text -match '\[LIVE\] FAIL') { exit 1 }
exit 0
