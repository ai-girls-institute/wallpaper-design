param(
    [Parameter(Mandatory = $true)][string]$OutputPath,
    [Parameter(Mandatory = $true)][string]$StopPath,
    [Parameter(Mandatory = $true)][string]$HeartbeatPath
)
# Production telemetry only. No tests, control calls, or overclocking methods.
# Keep this file UTF-8 with BOM for Windows PowerShell 5.1.
$ErrorActionPreference = 'Stop'
function Assert-AwccOutputPaths {
    # Check every directory once per publication, without provider enumeration.
    $checkPath=[IO.Path]::GetDirectoryName([IO.Path]::GetFullPath($OutputPath))
    while ($checkPath) {
        if([IO.File]::GetAttributes($checkPath) -band [IO.FileAttributes]::ReparsePoint){throw 'Redirected publication folder.'}
        $checkPath=[IO.Path]::GetDirectoryName($checkPath)
    }
    foreach($file in @($OutputPath,($OutputPath+'.last-publish-error.json'))){
        try {
            if([IO.File]::GetAttributes($file) -band [IO.FileAttributes]::ReparsePoint){throw 'Redirected publication file.'}
        } catch [IO.FileNotFoundException] { }
    }
}

function Write-AwccJson([string]$Destination,[string]$Json) {
    Assert-AwccOutputPaths
    $temp=$Destination+'.'+[Guid]::NewGuid().ToString('N')+'.tmp'
    $stream=[IO.File]::Open($temp,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
    try {
        $bytes=[Text.Encoding]::UTF8.GetBytes($Json)
        $stream.Write($bytes,0,$bytes.Length)
    } finally { $stream.Dispose() }
    try {
        for($attempt=0;$attempt -lt 4;$attempt++){
            try {
                if([IO.File]::Exists($Destination)){
                    [IO.File]::Replace($temp,$Destination,[System.Management.Automation.Language.NullString]::Value)
                } else { [IO.File]::Move($temp,$Destination) }
                return
            } catch [IO.IOException] {
                if($attempt -ge 3){throw}
                Start-Sleep -Milliseconds (10 * ($attempt+1))
            }
        }
    } finally {
        if([IO.File]::Exists($temp)){[IO.File]::Delete($temp)}
    }
}
Assert-AwccOutputPaths
$awccMutex = New-Object System.Threading.Mutex($false, 'Local\MornyeWallpaperAlienwareSensors')
$awccOwnsMutex = $false
try {
    try { $awccOwnsMutex = $awccMutex.WaitOne(0) }
    catch [System.Threading.AbandonedMutexException] { $awccOwnsMutex = $true }
    if (-not $awccOwnsMutex) { exit 17 }
    $awccDirectory = Split-Path -Parent $OutputPath
    if (-not (Test-Path -LiteralPath $awccDirectory -PathType Container)) {
        New-Item -ItemType Directory -Path $awccDirectory -Force | Out-Null
    }
    $awccIdentity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $awccPrincipal = New-Object Security.Principal.WindowsPrincipal($awccIdentity)
    $awccElevated = $awccPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
    $awccBootId = [Guid]::NewGuid().ToString()
    $awccCollectorRevision = 'on-demand-02'
    $awccManaged = $true

    function Publish-AwccState($State) {
        $State['schemaVersion'] = 1
        $State['collectorRevision'] = $awccCollectorRevision
        $State['sessionId'] = $awccBootId
        $State['timestampMs'] = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
        $State['timestamp'] = [DateTimeOffset]::Now.ToString('o')
        $State['source'] = 'Alienware firmware / AWCC WMI'
        Write-AwccJson $OutputPath ($State | ConvertTo-Json -Compress -Depth 8)
    }

    function Convert-AwccResourceId([uint32]$Descriptor, [string]$Kind) {
        # Thermal_Information/3 returns SENSOR_ID | 0x0100 for a temperature.
        # Operations 4 and 5 expect only the actual ID in argument byte 1.
        # Keep roles from the enumerated fan/sensor counts, without CPU/GPU guesses.
        if ($Descriptor -gt 511 -or ($Kind -eq 'fan' -and $Descriptor -gt 255)) {
            throw ('Unsupported thermal descriptor: 0x{0:X8} ({1}).' -f $Descriptor, $Kind)
        }
        return [byte]($Descriptor -band 255)
    }

    function Save-AwccPublicationError($Failure) {
        $awccPublicationError = [ordered]@{
            timestamp = [DateTimeOffset]::Now.ToString('o')
            collectorRevision = $awccCollectorRevision
            sessionId = $awccBootId
            message = $Failure.Exception.Message
        }
        try {
            Write-AwccJson ($OutputPath+'.last-publish-error.json') ($awccPublicationError | ConvertTo-Json -Compress)
        } catch { Write-Warning 'Alienware export and publication error record could not be written.' }
    }

    function Read-AwccThermal($Instance, [byte]$Operation, [byte]$ResourceId = 0) {
        # Explicit read-only allowlist from kernel.org's AWCC WMI documentation.
        if ($Operation -notin @(2, 3, 4, 5)) { throw 'Thermal operation is not permitted.' }
        $awccArgument = [uint32]$Operation -bor ([uint32]$ResourceId -shl 8)
        $awccResponse = Invoke-CimMethod -InputObject $Instance -MethodName 'Thermal_Information' -Arguments @{arg2 = $awccArgument}
        if ($null -eq $awccResponse.argr) { throw 'Missing thermal response.' }
        return [uint32]$awccResponse.argr
    }

    function Read-AwccFanSensors($Instance, [byte]$Operation, [byte]$FanId, [byte]$Index = 0) {
        if ($Operation -notin @(1, 2)) { throw 'Fan sensor operation is not permitted.' }
        $awccArgument = [uint32]$Operation -bor ([uint32]$FanId -shl 8) -bor ([uint32]$Index -shl 16)
        $awccResponse = Invoke-CimMethod -InputObject $Instance -MethodName 'GetFanSensors' -Arguments @{arg2 = $awccArgument}
        if ($null -eq $awccResponse.argr) { throw 'Missing fan sensor response.' }
        return [uint32]$awccResponse.argr
    }

    if (-not $awccElevated) {
        Publish-AwccState ([ordered]@{status = 'permission_required'; sensors = @(); fans = @(); message = 'Windows 要求管理员权限读取 Alienware 传感器；请完成一次管理员安装。'})
        exit 5
    }
    function Test-ManagedSessionActive([DateTimeOffset]$Started, [string]$StopPath, [string]$HeartbeatPath) {
        if (Test-Path -LiteralPath $StopPath) { return $false }
        if (([DateTimeOffset]::UtcNow - $Started).TotalSeconds -gt 15) {
            if (-not (Test-Path -LiteralPath $HeartbeatPath)) { return $false }
            if (([DateTime]::UtcNow - (Get-Item -LiteralPath $HeartbeatPath).LastWriteTimeUtc).TotalSeconds -gt 12) { return $false }
        }
        return $true
    }

    function Get-AwccMapPrefix([string]$Path) {
        $normalized=[IO.Path]::GetFullPath($Path).ToLowerInvariant()
        $sha=[Security.Cryptography.SHA256]::Create()
        try { $bytes=$sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($normalized)) }
        finally { $sha.Dispose() }
        $id=[BitConverter]::ToString($bytes).Replace('-','').Substring(0,24).ToLowerInvariant()
        return 'Local\Mornye-AWCC-1-'+$id+'-'
    }

    function Get-AwccRequest([string]$Name) {
        # An ordinary client can request only all readouts or one enumerated
        # temperature ID. No paths, firmware methods, or commands come from it.
        $map=$null
        $view=$null
        try {
            $map=[IO.MemoryMappedFiles.MemoryMappedFile]::OpenExisting($Name,[IO.MemoryMappedFiles.MemoryMappedFileRights]::Read)
            $view=$map.CreateViewAccessor(0,8,[IO.MemoryMappedFiles.MemoryMappedFileAccess]::Read)
            $value=$view.ReadInt64(0)
            $age=[DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds() - ($value -shr 10)
            $mode=[int]($value -band 1023)
            if($age -ge -200 -and $age -lt 3500 -and $mode -ge 1 -and $mode -le 257){return $mode}
        } catch [IO.FileNotFoundException] {
            # Client not running or asleep.
        } catch {
            # A malformed or inaccessible mapping must never control an operation.
        } finally {
            if($null -ne $view){$view.Dispose()}
            if($null -ne $map){$map.Dispose()}
        }
        return 0
    }

    function Get-AwccMode([string]$Prefix) {
        $desktop=Get-AwccRequest ($Prefix+'desktop')
        $preview=Get-AwccRequest ($Prefix+'preview')
        if($preview -and $desktop -and $preview -ne $desktop){return 257}
        return [Math]::Max([int]$desktop,[int]$preview)
    }

    function Get-AwccInventory {
        $instances=@(Get-CimInstance -Namespace 'root/wmi' -ClassName 'AWCCWmiMethodFunction' | Where-Object { $_.Active })
        if($instances.Count -ne 1){throw 'Alienware active interface is missing or ambiguous.'}
        $instance=$instances[0]
        $description=Read-AwccThermal $instance 2
        $fans=$description -band 255
        $sensors=($description -shr 8) -band 255
        if($description -eq [uint32]::MaxValue -or $fans -gt 16 -or $sensors -gt 32 -or ($fans+$sensors) -eq 0){
            throw 'Invalid thermal resource description.'
        }
        $resources=@()
        $known=@{}
        $failures=@()
        for($index=0;$index -lt ($fans+$sensors);$index++){
            $kind=if($index -lt $fans){'fan'}else{'temperature'}
            try {
                $descriptor=Read-AwccThermal $instance 3 ([byte]$index)
                $id=Convert-AwccResourceId $descriptor $kind
                $key='0x{0:X2}' -f $id
                $token=$kind+':'+$key
                if($known.ContainsKey($token)){throw 'Duplicate thermal identifier.'}
                $known[$token]=$true
                $links=@()
                if($kind -eq 'fan'){
                    try {
                        $count=Read-AwccFanSensors $instance 1 $id
                        if($count -gt 32){throw 'Invalid fan association count.'}
                        for($i=0;$i -lt $count;$i++){
                            $linked=Read-AwccFanSensors $instance 2 $id ([byte]$i)
                            $links+=('0x{0:X2}' -f (Convert-AwccResourceId $linked 'temperature'))
                        }
                    } catch {
                        $failures+=@{stage='related_temperatures';index=$index;key=$key;message=$_.Exception.Message}
                    }
                }
                $resources+=@{index=$index;kind=$kind;id=[int]$id;key=$key;descriptor=('0x{0:X8}' -f $descriptor);relatedTemperatureKeys=$links}
            } catch {
                $failures+=@{stage='enumeration';index=$index;kind=$kind;message=$_.Exception.Message}
            }
        }
        return @{instance=$instance;expires=[DateTimeOffset]::UtcNow.AddMinutes(5);resources=$resources;
            expectedFans=$fans;expectedTemperatures=$sensors;failures=$failures;thermalDescription=('0x{0:X8}' -f $description)}
    }

    function Get-AwccValues($Inventory,[int]$Mode) {
        if($Mode -lt 1 -or $Mode -gt 257){throw 'Unsupported measurement request.'}
        $full=$Mode -eq 257
        $temperatures=@()
        $fans=@()
        $failures=@($Inventory.failures)
        $good=0
        $attempts=0
        foreach($item in $Inventory.resources){
            $id=[byte]$item.id
            $v=$null
            if($item.kind -eq 'fan'){
                if($full){
                    try {
                        $attempts++
                        $rpm=Read-AwccThermal $Inventory.instance 5 $id
                        if($rpm -gt 60000){throw 'Invalid fan RPM.'}
                        $v=[int]$rpm
                        $good++
                    } catch {
                        $failures+=@{stage='rpm';index=$item.index;key=$item.key;message=$_.Exception.Message}
                    }
                }
                $fans+=@{key=$item.key;id=$item.id;descriptor=$item.descriptor;rpm=$v;relatedTemperatureKeys=$item.relatedTemperatureKeys}
            } elseif($item.kind -eq 'temperature'){
                if($full -or $id -eq ($Mode-1)){
                    try {
                        $attempts++
                        $temp=Read-AwccThermal $Inventory.instance 4 $id
                        if($temp -lt 1 -or $temp -gt 150){throw 'Invalid sensor temperature.'}
                        $v=[int]$temp
                        $good++
                    } catch {
                        $failures+=@{stage='temperature';index=$item.index;key=$item.key;message=$_.Exception.Message}
                    }
                }
                $temperatures+=@{key=$item.key;id=$item.id;descriptor=$item.descriptor;label=('AWCC 温度 '+$item.key);valueC=$v}
            }
        }
        if(!$attempts){$failures+=@{stage='selection';message='Selected temperature identifier is unavailable.'}}
        $status=if(!$good){'offline'}elseif($failures.Count -or !$full){'partial'}else{'online'}
        $message=if(!$good){'温度暂时不可用，等待读取器重新发现传感器。'}elseif(!$full){'正在读取选定的温度，打开来源设置可读取其他传感器。'}else{'已读取温度与风扇，传感器归属以用户选择为准。'}
        return [ordered]@{status=$status;sensors=$temperatures;fans=$fans;readErrors=$failures;
            resources=$Inventory.resources;thermalDescription=$Inventory.thermalDescription;
            expectedFans=$Inventory.expectedFans;expectedTemperatures=$Inventory.expectedTemperatures;
            mode=$(if($full){'all'}else{'selected'});measurements=$attempts;message=$message}
    }

    $awccPrefix=Get-AwccMapPrefix $OutputPath
    $awccInventory=$null
    $awccLastPoll=[DateTimeOffset]::MinValue
    $awccDiscoveryCount=0
    $awccReadingCount=0
    $awccIdle=$false
    $managedStarted=[DateTimeOffset]::UtcNow
    while ($true) {
        if ($awccManaged -and -not (Test-ManagedSessionActive $managedStarted $StopPath $HeartbeatPath)) { break }
        $awccMode=Get-AwccMode $awccPrefix
        if(!$awccMode){
            if(!$awccIdle){
                try {
                    Publish-AwccState ([ordered]@{status='offline';mode='idle';sensors=@();fans=@();
                        discoveries=$awccDiscoveryCount;readCycles=$awccReadingCount;measurements=0;message='温度采集已休眠，等待客户端请求。'})
                    $awccIdle=$true
                } catch { Save-AwccPublicationError $_ }
            }
            $awccInventory=$null
            Start-Sleep -Milliseconds 850
            continue
        }
        $awccIdle=$false
        $awccNow=[DateTimeOffset]::UtcNow
        $gap=($awccNow-$awccLastPoll).TotalSeconds
        $awccLastPoll=$awccNow
        try {
            if($null -eq $awccInventory -or $awccNow -ge $awccInventory.expires -or $gap -gt 6 -or $gap -lt 0){
                $awccInventory=Get-AwccInventory
                $awccDiscoveryCount++
            }
            $awccState=Get-AwccValues $awccInventory $awccMode
            if($awccState.readErrors.Count){
                # Refresh promptly after a read failure. A persistent bad secondary
                # descriptor must not force a full enumeration every two seconds.
                if($awccState.status -eq 'offline'){$awccInventory=$null}
                else {
                    $retry=$awccNow.AddSeconds(15)
                    if($retry -lt $awccInventory.expires){$awccInventory.expires=$retry}
                }
            }
        } catch {
            $awccInventory=$null
            $awccState=[ordered]@{status='offline';mode='unavailable';sensors=@();fans=@();measurements=0;
                message=('温度接口暂时不可用。'+$_.Exception.Message)}
        }
        $awccReadingCount++
        $awccState['discoveries']=$awccDiscoveryCount
        $awccState['readCycles']=$awccReadingCount
        try { Publish-AwccState $awccState } catch { Save-AwccPublicationError $_ }
        Start-Sleep -Seconds 2
    }
} finally {
    if ($awccOwnsMutex) { $awccMutex.ReleaseMutex() }
    $awccMutex.Dispose()
}
