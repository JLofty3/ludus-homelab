param(
    [string]$Domain = "",
    [string]$Tagline = "SECURE NETWORK  |  AUTHORIZED ACCESS ONLY",
    [string]$OutDir = "C:\ProgramData\RangeWallpaper",
    [switch]$ReapplyOnly
)
# Generate a per-range, domain-branded desktop wallpaper (enterprise/cyber style)
# with System.Drawing, then force it for every user and LOCK it so nothing can swap
# it back - in particular Ludus's default BGInfo wallpaper, which otherwise re-applies
# itself at every logon. With -ReapplyOnly we skip generation and only re-assert the
# policy + stop BGInfo (used by the logon scheduled task). $host is a reserved
# automatic variable, so the computer name is kept in $machine.
$ErrorActionPreference = 'Stop'
$out = Join-Path $OutDir "range-wallpaper.jpg"

if (-not $ReapplyOnly) {
    Add-Type -AssemblyName System.Drawing

    # Resolve the label: explicit -Domain wins; else the box's AD domain; else its name.
    if ([string]::IsNullOrWhiteSpace($Domain)) {
        try {
            $cs = Get-CimInstance Win32_ComputerSystem
            if ($cs.PartOfDomain) { $Domain = $cs.Domain } else { $Domain = $cs.Name }
        } catch { $Domain = $env:COMPUTERNAME }
    }
    $full    = $Domain.ToLower()
    $short   = (($Domain -split '\.')[0]).ToUpper()
    $machine = $env:COMPUTERNAME

    $W = 1920; $H = 1080
    $bmp = New-Object System.Drawing.Bitmap($W, $H)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.SmoothingMode = [System.Drawing.Drawing2D.SmoothingMode]::AntiAlias
    $g.TextRenderingHint = [System.Drawing.Text.TextRenderingHint]::ClearTypeGridFit

    try {
        # Background: diagonal gradient, deep navy -> near black.
        $rect = New-Object System.Drawing.Rectangle(0, 0, $W, $H)
        $c1 = [System.Drawing.Color]::FromArgb(255, 11, 22, 41)
        $c2 = [System.Drawing.Color]::FromArgb(255, 3, 6, 13)
        $bg = New-Object System.Drawing.Drawing2D.LinearGradientBrush($rect, $c1, $c2, 55.0)
        $g.FillRectangle($bg, $rect)
        $bg.Dispose()

        $accent = [System.Drawing.Color]::FromArgb(255, 56, 189, 248)   # cyan

        # Faint grid.
        $gridPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(16, 120, 170, 210), 1)
        for ($x = 0; $x -le $W; $x += 64) { $g.DrawLine($gridPen, $x, 0, $x, $H) }
        for ($y = 0; $y -le $H; $y += 64) { $g.DrawLine($gridPen, 0, $y, $W, $y) }
        $gridPen.Dispose()

        # Concentric rings (radar/network motif), subtle.
        $cx = [int]($W * 0.5); $cy = [int]($H * 0.40)
        $ringPen = New-Object System.Drawing.Pen([System.Drawing.Color]::FromArgb(26, 56, 189, 248), 2)
        foreach ($r in 150, 300, 470, 650) { $g.DrawEllipse($ringPen, ($cx - $r), ($cy - $r), (2 * $r), (2 * $r)) }
        $ringPen.Dispose()

        $sf = New-Object System.Drawing.StringFormat
        $sf.Alignment = [System.Drawing.StringAlignment]::Center

        # Title: short domain name, large.
        $titleFont = New-Object System.Drawing.Font("Segoe UI", 92, [System.Drawing.FontStyle]::Bold)
        $white = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(255, 238, 246, 255))
        $titleRect = New-Object System.Drawing.RectangleF(0, ($cy - 80), $W, 170)
        $g.DrawString($short, $titleFont, $white, $titleRect, $sf)

        # Accent underline, scaled to the title width.
        $ts = $g.MeasureString($short, $titleFont)
        $uw = [Math]::Min([double]($ts.Width * 0.5), 620.0)
        $underPen = New-Object System.Drawing.Pen($accent, 4)
        $g.DrawLine($underPen, [single]($W / 2 - $uw / 2), [single]($cy + 96), [single]($W / 2 + $uw / 2), [single]($cy + 96))
        $underPen.Dispose()

        # Full domain under the line (mono, accent).
        $subFont = New-Object System.Drawing.Font("Consolas", 26)
        $subBrush = New-Object System.Drawing.SolidBrush($accent)
        $subRect = New-Object System.Drawing.RectangleF(0, ($cy + 110), $W, 50)
        $g.DrawString($full, $subFont, $subBrush, $subRect, $sf)

        # Tagline.
        $tagFont = New-Object System.Drawing.Font("Segoe UI", 20)
        $gray = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(205, 150, 172, 194))
        $tagRect = New-Object System.Drawing.RectangleF(0, ($cy + 165), $W, 44)
        $g.DrawString($Tagline, $tagFont, $gray, $tagRect, $sf)

        # Footer: host (left), classification (right).
        $mono = New-Object System.Drawing.Font("Consolas", 18)
        $g.DrawString("HOST: $machine", $mono, $gray, 64, ($H - 76))
        $sfR = New-Object System.Drawing.StringFormat
        $sfR.Alignment = [System.Drawing.StringAlignment]::Far
        $footR = New-Object System.Drawing.RectangleF(0, ($H - 76), ($W - 64), 40)
        $redBrush = New-Object System.Drawing.SolidBrush([System.Drawing.Color]::FromArgb(230, 248, 113, 113))
        $g.DrawString("RESTRICTED - MONITORED", $mono, $redBrush, $footR, $sfR)

        $titleFont.Dispose(); $white.Dispose(); $subFont.Dispose(); $subBrush.Dispose()
        $tagFont.Dispose(); $gray.Dispose(); $mono.Dispose(); $redBrush.Dispose(); $sf.Dispose(); $sfR.Dispose()

        New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
        $bmp.Save($out, [System.Drawing.Imaging.ImageFormat]::Jpeg)
    }
    finally {
        $g.Dispose(); $bmp.Dispose()
    }
}

# Stop Ludus's default BGInfo wallpaper from re-asserting itself. BGInfo re-renders
# the system-info wallpaper at logon (via a Run entry / scheduled task) and would
# otherwise overwrite ours. All best-effort - a missing BGInfo is fine.
try {
    Get-Process -Name Bginfo, Bginfo64 -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    $runKeys = @(
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
        "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Run",
        "HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\RunOnce"
    )
    foreach ($rk in $runKeys) {
        if (Test-Path $rk) {
            $props = Get-ItemProperty -Path $rk
            foreach ($p in $props.PSObject.Properties) {
                if ($p.Value -is [string] -and $p.Value -match "bginfo") {
                    Remove-ItemProperty -Path $rk -Name $p.Name -ErrorAction SilentlyContinue
                }
            }
        }
    }
    Get-ScheduledTask -ErrorAction SilentlyContinue | Where-Object {
        $_.TaskName -match "bginfo" -or (($_.Actions | ForEach-Object { $_.Execute }) -match "bginfo")
    } | ForEach-Object {
        Disable-ScheduledTask -TaskName $_.TaskName -TaskPath $_.TaskPath -ErrorAction SilentlyContinue | Out-Null
    }
} catch { }

# Force the wallpaper for every user via the Desktop Wallpaper policy, and lock it
# with NoChangingWallPaper so a per-user setter (BGInfo) can't swap it at logon.
$pol = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"
if (-not (Test-Path $pol)) { New-Item -Path $pol -Force | Out-Null }
Set-ItemProperty -Path $pol -Name "Wallpaper" -Value $out
Set-ItemProperty -Path $pol -Name "WallpaperStyle" -Value "10"   # 10 = fill

$ad = "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\ActiveDesktop"
if (-not (Test-Path $ad)) { New-Item -Path $ad -Force | Out-Null }
Set-ItemProperty -Path $ad -Name "NoChangingWallPaper" -Value 1 -Type DWord

# Apply to the current session too, best-effort.
try {
    Set-ItemProperty -Path "HKCU:\Control Panel\Desktop" -Name "WallPaper" -Value $out
    Add-Type -Namespace Win32 -Name Wp -MemberDefinition '[DllImport("user32.dll", CharSet=CharSet.Auto)] public static extern int SystemParametersInfo(int a, int b, string c, int d);'
    [Win32.Wp]::SystemParametersInfo(20, 0, $out, 3) | Out-Null
} catch { }

Write-Output "Range wallpaper applied and locked -> $out"
