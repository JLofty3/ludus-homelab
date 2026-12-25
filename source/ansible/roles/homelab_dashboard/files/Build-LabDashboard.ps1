param([Parameter(Mandatory = $true)][string]$DataPath)
# Builds a local "Lab Dashboard" landing page listing this range's tool URLs and
# logins, plus a Public Desktop shortcut to it. Tool addresses are worked out on
# the box from its own 10.<range>.<vlan>.<octet> address, so the right range number
# is used without baking it in at build time. Best-effort: never fails the deploy.
$ErrorActionPreference = 'Stop'

$data = Get-Content -Raw -Path $DataPath | ConvertFrom-Json
$dir = Split-Path -Parent $DataPath
$out = Join-Path $dir 'dashboard.html'

# This box's range number = the second octet of its 10.x.y.z lab address.
$rn = $null
try {
    $ip = (Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -like '10.*' } | Select-Object -First 1).IPAddress
    if ($ip) { $rn = ($ip -split '\.')[1] }
} catch { }

function Enc($s) { if ($null -eq $s) { return '' } [System.Net.WebUtility]::HtmlEncode([string]$s) }

$rows = ''
foreach ($t in @($data.tools)) {
    $url = ''
    if ($t.url_template -and $null -ne $rn) {
        $tip = "10.$rn.$($t.vlan).$($t.octet)"
        $url = [string]$t.url_template -replace '\{ip\}', $tip
    }
    $addr = if ($url -and $url -like 'http*') { "<a href=""$url"">$(Enc $url)</a>" } else { Enc $url }
    $user = if ($t.username) { Enc $t.username } else { '<span class="muted">-</span>' }
    $pass = if ($t.password) { Enc $t.password } else { '<span class="muted">-</span>' }
    $rows += "<tr><td>$(Enc $t.label)</td><td>$addr</td><td>$user</td><td>$pass</td></tr>`n"
}
if (-not $rows) { $rows = '<tr><td colspan="4" class="muted">No tool servers in this range.</td></tr>' }

$domain = Enc $data.domain
$domLine = if ($domain) { "Domain: <code>$domain</code> &middot; " } else { '' }
$stamp = Get-Date -Format 'yyyy-MM-dd HH:mm'

$html = @"
<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Lab Dashboard</title>
<style>
 body{font-family:'Segoe UI',system-ui,sans-serif;background:#0b1526;color:#e7f1fb;margin:0;padding:32px}
 h1{font-weight:700;letter-spacing:.04em;margin:0 0 4px}
 .sub{color:#9db4cc;margin-bottom:22px;font-size:.95rem}
 table{border-collapse:collapse;width:100%;max-width:920px;background:#111e30;border:1px solid #24364d;border-radius:10px;overflow:hidden}
 th,td{text-align:left;padding:11px 14px;border-bottom:1px solid #1d2d42;vertical-align:top}
 tr:last-child td{border-bottom:none}
 th{background:#16263c;color:#9db4cc;font-size:.78rem;text-transform:uppercase;letter-spacing:.06em}
 a{color:#56bdf8;text-decoration:none}a:hover{text-decoration:underline}
 .muted{color:#60798f}
 code{background:#0b1526;padding:2px 6px;border-radius:5px}
 .foot{color:#60798f;font-size:.8rem;margin-top:16px}
</style></head><body>
<h1>Lab Dashboard</h1>
<div class="sub">${domLine}Range tools and logins. Default account passwords are <code>password</code> unless you've reset them.</div>
<table><thead><tr><th>Tool</th><th>Address</th><th>User</th><th>Password</th></tr></thead>
<tbody>
$rows
</tbody></table>
<div class="foot">Generated $stamp on this endpoint.</div>
</body></html>
"@
Set-Content -Path $out -Value $html -Encoding UTF8

# A desktop shortcut for every user (opens the page in the default browser).
try {
    $shell = New-Object -ComObject WScript.Shell
    $sc = $shell.CreateShortcut('C:\Users\Public\Desktop\Lab Dashboard.lnk')
    $sc.TargetPath = $out
    $sc.Save()
} catch { }

Write-Output "Lab dashboard written to $out"
