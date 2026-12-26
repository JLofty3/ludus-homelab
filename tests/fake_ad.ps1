# A tiny in-memory Active Directory, so the homelab_ad_users script can be run
# without Windows. It is strict where real AD is strict (parameter types, parents
# must exist, unique names) because the script swallows errors per object.
# Usage: pwsh fake_ad.ps1 <script.ps1> <params.json> [runs] [failDomainLookups] [more.ps1 ...]
# Extra scripts run afterwards against the same directory; their output is returned.
param([string]$ScriptPath, [string]$ParamsPath, [int]$Runs = 1, [int]$NotReady = 0, [string]$Then = '', [string]$Params2 = '')
$global:DN = 'DC=range,DC=lab'; $global:OU = @{}; $global:GR = @{}; $global:US = @{}; $global:ACL = @{}; $global:NotReady = $NotReady
# Built-in groups the planting can drop people into (plus Domain Admins for nesting).
foreach ($g in 'Domain Admins', 'Backup Operators', 'Account Operators', 'Server Operators', 'DnsAdmins', 'Print Operators') { $global:GR[$g] = [Collections.ArrayList]@() }
function global:Import-Module { }
function global:Start-Sleep { }
# Windows PowerShell 5.1 (what Ansible runs on the DC) emits a JSON array as ONE
# object; PowerShell 7 unrolls it. Reproduce 5.1.
function global:ConvertFrom-Json { param([Parameter(Position = 0, ValueFromPipeline)][string]$InputObject)
  process { Microsoft.PowerShell.Utility\ConvertFrom-Json -InputObject $InputObject -NoEnumerate } }
function global:Get-ADDomain { [CmdletBinding()] param()
  if ($global:NotReady -gt 0) { $global:NotReady--; throw 'Unable to find a default server with Active Directory Web Services running.' }
  [pscustomobject]@{ DistinguishedName = $global:DN; DNSRoot = 'range.lab' } }
function global:Test-Parent([string]$p) { if ($p -ne $global:DN -and $p -ne "CN=Users,$global:DN" -and -not ($global:OU.Values -contains $p)) { throw "Directory object not found: $p" } }
function global:Get-Wanted([string]$f) { if ($f -notmatch "^(Name|SamAccountName) -eq '([^']*)'$") { throw "bad filter: $f" }; $Matches[2] }
function global:Get-ADOrganizationalUnit { [CmdletBinding()] param([string]$Filter, [string]$SearchBase, [string]$SearchScope)
  $n = Get-Wanted $Filter; if ($global:OU[$n]) { [pscustomobject]@{ Name = $n } } }
function global:New-ADOrganizationalUnit { [CmdletBinding()] param([string]$Name, [string]$Path, [bool]$ProtectedFromAccidentalDeletion)
  Test-Parent $Path; if ($global:OU[$Name]) { throw 'exists' }; $global:OU[$Name] = "OU=$Name,$Path" }
function global:Get-ADGroup { [CmdletBinding()] param([string]$Filter) $n = Get-Wanted $Filter; if ($global:GR.ContainsKey($n)) { [pscustomobject]@{ Name = $n } } }
function global:New-ADGroup { [CmdletBinding()] param([string]$Name, [string]$GroupScope, [string]$Path)
  Test-Parent $Path; if (-not $global:GR.ContainsKey($Name)) { $global:GR[$Name] = [Collections.ArrayList]@() } }
function global:Add-ADGroupMember { [CmdletBinding()] param([string]$Identity, [string[]]$Members)
  if (-not $global:GR.ContainsKey($Identity)) { throw "no such group: $Identity" }
  foreach ($m in $Members) { if ($global:GR[$Identity] -notcontains $m) { [void]$global:GR[$Identity].Add($m) } } }
function global:Remove-ADGroupMember { [CmdletBinding()] param([string]$Identity, [string[]]$Members, [switch]$Confirm)
  if (-not $global:GR.ContainsKey($Identity)) { throw "no such group: $Identity" }
  foreach ($m in $Members) { $global:GR[$Identity].Remove($m) } }
function global:Remove-ADGroup { [CmdletBinding()] param([Parameter(Position = 0)][string]$Identity, [switch]$Confirm) [void]$global:GR.Remove($Identity) }
function global:Remove-ADUser { [CmdletBinding()] param([Parameter(Position = 0)][string]$Identity, [switch]$Confirm)
  if (-not $global:US.ContainsKey($Identity)) { throw "no such user: $Identity" }
  $global:US.Remove($Identity); foreach ($g in $global:GR.Keys) { $global:GR[$g].Remove($Identity) } }
function global:Get-ADGroupMember { [CmdletBinding()] param([Parameter(Position = 0)][string]$Identity, [switch]$Recursive)
  if (-not $global:GR.ContainsKey($Identity)) { throw "no such group: $Identity" }
  $out = foreach ($m in $global:GR[$Identity]) {
    if ($Recursive -and $global:GR.ContainsKey($m)) { Get-ADGroupMember -Identity $m -Recursive }
    else { [pscustomobject]@{ SamAccountName = $m } } }
  @($out) }
function global:Get-ADUser { [CmdletBinding()] param([Parameter(Position = 0)][string]$Identity, [string]$Filter, [string[]]$Properties)
  if ($Filter -eq 'Enabled -eq $true') { return $global:US.Values }
  $n = if ($Filter) { Get-Wanted $Filter } else { $Identity }
  if ($global:US[$n]) { $global:US[$n] } elseif (-not $Filter) { throw "Cannot find an object with identity: '$n'" } }
function global:New-ADUser { [CmdletBinding()] param([string]$Name, [string]$GivenName, [string]$Surname, [string]$SamAccountName, [string]$UserPrincipalName,
    [securestring]$AccountPassword, [bool]$Enabled, [string]$Path, [string]$Department, [string]$Description, [string[]]$ServicePrincipalNames, [bool]$PasswordNeverExpires)
  if (-not $Path) { $Path = $global:DN }; Test-Parent $Path
  if ($global:US[$SamAccountName]) { throw 'account exists' }; if ($global:US.Values | Where-Object { $_.DistinguishedName -eq "CN=$Name,$Path" }) { throw 'name in use' }
  $pw = [Net.NetworkCredential]::new('', $AccountPassword).Password
  $global:US[$SamAccountName] = [pscustomobject]@{ Name = $Name; Surname = $Surname; SamAccountName = $SamAccountName; DistinguishedName = "CN=$Name,$Path"; SID = "S-$SamAccountName"
    Password = $pw; Department = $Department; Description = $Description; SPN = @($ServicePrincipalNames); NoPreAuth = $false; Deleg = $false } |
    Add-Member -PassThru ScriptProperty ServicePrincipalNames { @($this.SPN | Where-Object { $_ }) } |
    Add-Member -PassThru ScriptProperty DoesNotRequirePreAuth { $this.NoPreAuth } |
    Add-Member -PassThru ScriptProperty TrustedForDelegation { $this.Deleg } }
function global:Set-ADUser { [CmdletBinding()] param([Parameter(Position = 0)][string]$Identity, [hashtable]$ServicePrincipalNames, [string]$Description, [string[]]$Clear)
  if (-not $global:US[$Identity]) { throw 'no such user' }
  if ($ServicePrincipalNames) { $global:US[$Identity].SPN = @($ServicePrincipalNames.Replace) }
  if ($Description) { $global:US[$Identity].Description = $Description }
  if ($Clear -contains 'Description') { $global:US[$Identity].Description = $null } }
function global:Set-ADAccountControl { [CmdletBinding()] param([Parameter(Position = 0)][string]$Identity, [bool]$DoesNotRequirePreAuth, [bool]$TrustedForDelegation)
  if (-not $global:US[$Identity]) { throw 'no such user' }
  if ($PSBoundParameters.ContainsKey('DoesNotRequirePreAuth')) { $global:US[$Identity].NoPreAuth = $DoesNotRequirePreAuth }
  if ($PSBoundParameters.ContainsKey('TrustedForDelegation')) { $global:US[$Identity].Deleg = $TrustedForDelegation } }
function global:New-Object { param([Parameter(Position = 0)][string]$TypeName, [Parameter(Position = 1)][object[]]$ArgumentList)
  if ($TypeName -like '*ActiveDirectoryAccessRule') { return [pscustomobject]@{ Who = "$($ArgumentList[0])"; Right = "$($ArgumentList[1])"; ObjectType = "$($ArgumentList[3])" } }
  Microsoft.PowerShell.Utility\New-Object -TypeName $TypeName -ArgumentList $ArgumentList }
function global:Get-Acl { [CmdletBinding()] param([string]$Path)
  $dn = $Path -replace '^AD:\\', ''
  if ($dn -ne $global:DN -and -not ($global:US.Values | Where-Object DistinguishedName -eq $dn)) { throw "no such object $dn" }
  $o = [pscustomobject]@{ DN = $dn; Rules = [Collections.ArrayList]@($global:ACL[$dn] | Where-Object { $_ }) }
  $o | Add-Member ScriptProperty Access { $this.Rules | ForEach-Object { [pscustomobject]@{ ActiveDirectoryRights = $_.Right; AccessControlType = 'Allow'; IdentityReference = $_.Who -replace '^S-', 'RANGE\'; ObjectType = $_.ObjectType } } }
  $o | Add-Member ScriptMethod AddAccessRule { param($r) [void]$this.Rules.Add($r) }
  $o | Add-Member ScriptMethod PurgeAccessRules { param($id) @($this.Rules | Where-Object { $_.Who -eq "$id" }) | ForEach-Object { $this.Rules.Remove($_) } }; $o }
function global:Set-Acl { [CmdletBinding()] param([string]$Path, $AclObject) $global:ACL[($Path -replace '^AD:\\', '')] = @($AclObject.Rules) }
# Types that only exist on Windows
Add-Type 'namespace System.DirectoryServices { public enum ActiveDirectoryRights { GenericAll, ExtendedRight } }' -ErrorAction SilentlyContinue

$global:Ansible = [pscustomobject]@{ Result = $null; Failed = $false; Changed = $true }
$body = Get-Content -Raw $ScriptPath; $in = @{}; $err = $null
(Microsoft.PowerShell.Utility\ConvertFrom-Json (Get-Content -Raw $ParamsPath)).PSObject.Properties | ForEach-Object { $in[$_.Name] = $_.Value }
$log = for ($r = 0; $r -lt $Runs; $r++) { try { & ([scriptblock]::Create($body)) @in } catch { $err = "$_" } }
# A second run with its own params: plant, then reshuffle to a new scenario.
if ($Params2) {
  $in2 = @{}; (Microsoft.PowerShell.Utility\ConvertFrom-Json (Get-Content -Raw $Params2)).PSObject.Properties | ForEach-Object { $in2[$_.Name] = $_.Value }
  try { $log = & ([scriptblock]::Create($body)) @in2 } catch { $err = "$_" }
}
# What a member server looks like to the lab check
function global:Get-CimInstance { [pscustomobject]@{ PartOfDomain = $true; Domain = 'range.lab'; DomainRole = 3 } }
function global:Test-ComputerSecureChannel { [CmdletBinding()] param() $true }
function global:Get-Service { [CmdletBinding()] param([string]$Name)
  @{ 'Elastic Agent' = 'Running'; 'Sysmon64' = 'Running'; 'WazuhSvc' = 'Stopped' }.GetEnumerator() | Where-Object { $_.Key -like $Name } |
    ForEach-Object { [pscustomobject]@{ Name = $_.Key; Status = $_.Value } } }
$more = @($Then -split ';' | Where-Object { $_ } | ForEach-Object { try { (& ([scriptblock]::Create((Get-Content -Raw $_))) | Out-String).Trim() } catch { "ERROR: $_" } })
[pscustomobject]@{ then = $more; error = $err; output = "$log"; result = $global:Ansible.Result
  ous = @($global:OU.Keys | Sort-Object); users = @($global:US.Values | Sort-Object SamAccountName); groups = $global:GR; acl = $global:ACL } | ConvertTo-Json -Depth 6 -Compress
