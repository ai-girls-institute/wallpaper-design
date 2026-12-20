param([Parameter(Mandatory=$true)][string]$Root,[switch]$RunLoop,[switch]$Managed)
# No privileged worker or tasks are started. Only isolated local fixture functions.
$ErrorActionPreference='Stop'
$round=(Resolve-Path -LiteralPath "$PSScriptRoot\..").Path
$folder=(Resolve-Path -LiteralPath $Root).Path
if(!$folder.StartsWith((Join-Path $round 'companion\build\check-temp\'),[StringComparison]::OrdinalIgnoreCase)){throw 'Fixture must be under companion/build/check-temp'}
$OutputPath=Join-Path $folder 'alienware-live.json'
$source=if($Managed){"$round\companion\managed-awcc.ps1"}else{"$round\telemetry\awcc-sensors.ps1"}
$tokens=$null; $errors=$null
$parsed=[Management.Automation.Language.Parser]::ParseFile($source,[ref]$tokens,[ref]$errors)
if($errors){throw ($errors|Out-String)}
$defs=@($parsed.FindAll({param($n) $n -is [Management.Automation.Language.FunctionDefinitionAst]},$true))
foreach($fn in $defs){. ([scriptblock]::Create($fn.Extent.Text))}
$script:discovery=0
$script:methods=0
$script:simulateFailure=$false
$script:denyEnumeration=$false
function Get-CimInstance([string]$Namespace,[string]$ClassName){
    if($Namespace -ne 'root/wmi' -or $ClassName -ne 'AWCCWmiMethodFunction'){throw 'Wrong WMI class'}
    $script:discovery++
    if($script:denyEnumeration){throw 'fixture enumeration error'}
    return [pscustomobject]@{Active=$true;Fixture=$true}
}
function Invoke-CimMethod($InputObject,[string]$MethodName,$Arguments) {
    if(!$InputObject.Fixture){throw 'Not a fixture'}
    $script:methods++
    $op=$Arguments.arg2 -band 255
    $id=($Arguments.arg2 -shr 8) -band 255
    if($MethodName -eq 'Thermal_Information'){
        switch($op){
            2 {$value=0x05000204}
            3 {$value=@(50,59,51,60,257,262)[$id]}
            4 {
                if($script:simulateFailure -or $id -notin @(1,6)){throw 'Unknown temperature'}
                $value=if($id -eq 1){63}else{45}
            }
            5 {if($id -notin @(50,51,59,60)){throw 'Unknown fan'};$value=if($id -eq 59){0}else{1500}}
            default {throw 'Non-read method'}
        }
    }elseif($MethodName -eq 'GetFanSensors'){
        if($op -eq 1){$value=1}
        elseif($op -eq 2){$value=if($id -in @(50,59)){257}else{262}}
        else{throw 'Unexpected fan call'}
    }else{throw 'Unexpected method'}
    return [pscustomobject]@{argr=$value}
}
$awccCollectorRevision='on-demand-02'
$awccBootId='test-only'
if($RunLoop){
    # Execute the exact scheduling block with only the two mocked CIM functions.
    $text=[IO.File]::ReadAllText($source)
    $begin=$text.IndexOf('    $awccPrefix=Get-AwccMapPrefix')
    $end=$text.LastIndexOf('} finally {')
    if($begin -lt 0 -or $end -le $begin){throw 'Worker fragment missing'}
    $StopPath=Join-Path $folder 'stop.signal'
    $HeartbeatPath=Join-Path $folder 'owner.heartbeat'
    $awccManaged=$true
    & ([scriptblock]::Create($text.Substring($begin,$end-$begin)))
    [ordered]@{discoveries=$script:discovery;methods=$script:methods}|ConvertTo-Json -Compress
    return
}
function Confirm-Fixture($Condition,[string]$Message){if(!$Condition){throw $Message}}
$inventory=Get-AwccInventory
Confirm-Fixture ($inventory.resources.Count -eq 6 -and $script:discovery -eq 1 -and $script:methods -eq 15) 'Discovery counts'
$selected=Get-AwccValues $inventory 2
Confirm-Fixture ($script:methods -eq 16 -and $selected.measurements -eq 1 -and $selected.sensors[0].valueC -eq 63) 'Selected read'
Confirm-Fixture ($null -eq $selected.sensors[1].valueC -and $null -eq $selected.fans[0].rpm) 'Unpolled values must be null'
$all=Get-AwccValues $inventory 257
Confirm-Fixture ($script:methods -eq 22 -and $all.status -eq 'online' -and $all.measurements -eq 6 -and $all.fans[1].rpm -eq 0) 'Full read including real zero'
Confirm-Fixture ($all.sensors[1].valueC -eq 45 -and $all.fans[2].relatedTemperatureKeys[0] -eq '0x06') 'Full sensor relationships'
$other=Get-AwccValues $inventory 7
Confirm-Fixture ($other.sensors[1].valueC -eq 45 -and $null -eq $other.sensors[0].valueC -and $script:discovery -eq 1) 'No replay after change'
$invalid=Get-AwccValues $inventory 256
Confirm-Fixture ($invalid.status -eq 'offline' -and $invalid.measurements -eq 0 -and $script:methods -eq 23) 'Unknown selection must not make a call'
$script:simulateFailure=$true
$bad=Get-AwccValues $inventory 2
Confirm-Fixture ($bad.status -eq 'offline' -and $null -eq $bad.sensors[0].valueC -and $bad.readErrors.Count -eq 1) 'Fault must not repeat last temperature'
$script:simulateFailure=$false
$recovered=Get-AwccValues (Get-AwccInventory) 2
Confirm-Fixture ($recovered.sensors[0].valueC -eq 63 -and $script:discovery -eq 2) 'Inventory recovery'
$script:denyEnumeration=$true
$denied=$false
try {Get-AwccInventory|Out-Null}catch{$denied=$true}
Confirm-Fixture $denied 'Inventory failure must be visible'
$blocked=$false
try{Read-AwccThermal $inventory.instance 1 1|Out-Null}catch{$blocked=$true}
Confirm-Fixture $blocked 'No new firmware operations'
$blocked=$false
try{Read-AwccFanSensors $inventory.instance 3 1|Out-Null}catch{$blocked=$true}
Confirm-Fixture $blocked 'No new fan operations'
Publish-AwccState $all
Publish-AwccState $selected
$stored=Get-Content -LiteralPath $OutputPath -Encoding UTF8 -Raw|ConvertFrom-Json
Confirm-Fixture ($stored.mode -eq 'selected' -and $stored.sensors[0].valueC -eq 63 -and $null -eq $stored.fans[1].rpm) 'Atomic export'
Confirm-Fixture ((Get-AwccMode (Get-AwccMapPrefix $OutputPath)) -eq 0) 'Absent request stays idle'
[ordered]@{source=[IO.Path]::GetFileName($source);discoveryCalls=15;selectedCalls=1;fullCalls=6;failureAndRecovery=$true;staleCleared=$true;publication=$true;unrequestedMode=0}|ConvertTo-Json -Compress
