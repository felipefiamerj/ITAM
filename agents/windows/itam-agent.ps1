param(
  [string]$ConfigPath = '',
  [string]$BaseUrl = '',
  [string]$AgentToken = '',
  [string]$AssetId = '',
  [string]$ServiceTag = '',
  [string]$SerialNumber = '',
  [int]$TimeoutSec = 30,
  [int]$BatteryWarningPercent = 25,
  [int]$BatteryCriticalPercent = 15,
  [int]$DiskWarningFreePercent = 10,
  [int]$DiskCriticalFreePercent = 5,
  [int]$InventoryIntervalHours = 12,
  [string]$InventoryStatePath = '',
  [switch]$ForceInventory,
  [switch]$Loop,
  [int]$IntervalSeconds = 300,
  [switch]$PrintPayload
)

$ErrorActionPreference = 'Stop'

if (-not $ConfigPath) {
  $ConfigPath = Join-Path $PSScriptRoot 'itam-agent.config.json'
}

function ConvertTo-Hashtable {
  param([object]$InputObject)

  $table = @{}
  if (-not $InputObject) {
    return $table
  }

  foreach ($property in $InputObject.PSObject.Properties) {
    $table[$property.Name] = $property.Value
  }
  return $table
}

function Read-AgentConfig {
  param([string]$Path)

  if (-not (Test-Path $Path)) {
    return @{}
  }

  $raw = Get-Content -LiteralPath $Path -Raw
  if (-not $raw.Trim()) {
    return @{}
  }

  return ConvertTo-Hashtable -InputObject ($raw | ConvertFrom-Json)
}

function Get-ConfigValue {
  param(
    [hashtable]$Config,
    [string]$Name,
    [object]$CurrentValue
  )

  if ($null -ne $CurrentValue -and "$CurrentValue" -ne '') {
    return $CurrentValue
  }
  if ($Config.ContainsKey($Name) -and $null -ne $Config[$Name] -and "$($Config[$Name])" -ne '') {
    return $Config[$Name]
  }
  return $CurrentValue
}

function Get-PrimaryIPv4 {
  try {
    $address = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction Stop |
      Where-Object { $_.IPAddress -notlike '169.254.*' -and $_.IPAddress -ne '127.0.0.1' -and $_.PrefixOrigin -ne 'WellKnown' } |
      Sort-Object InterfaceMetric |
      Select-Object -First 1 -ExpandProperty IPAddress
    if ($address) {
      return $address
    }
  } catch {
  }

  try {
    return [System.Net.Dns]::GetHostAddresses([System.Net.Dns]::GetHostName()) |
      Where-Object { $_.AddressFamily -eq [System.Net.Sockets.AddressFamily]::InterNetwork -and $_.IPAddressToString -ne '127.0.0.1' } |
      Select-Object -First 1 -ExpandProperty IPAddressToString
  } catch {
    return ''
  }
}

function Get-SafeCimInstance {
  param(
    [string]$ClassName,
    [string]$Filter = ''
  )

  try {
    if ($Filter) {
      return Get-CimInstance -ClassName $ClassName -Filter $Filter -ErrorAction Stop
    }
    return Get-CimInstance -ClassName $ClassName -ErrorAction Stop
  } catch {
    return $null
  }
}

function Get-DiskSummary {
  $disks = @(Get-SafeCimInstance -ClassName 'Win32_LogicalDisk' -Filter 'DriveType=3')
  if (-not $disks -or $disks.Count -eq 0) {
    try {
      $driveItems = @()
      foreach ($drive in [System.IO.DriveInfo]::GetDrives()) {
        if ($drive.DriveType -ne [System.IO.DriveType]::Fixed -or -not $drive.IsReady -or $drive.TotalSize -le 0) {
          continue
        }
        $freePercent = [math]::Round(([double]$drive.AvailableFreeSpace / [double]$drive.TotalSize) * 100, 2)
        $driveItems += @{
          name = $drive.Name
          size_gb = [math]::Round(([double]$drive.TotalSize / 1GB), 2)
          free_gb = [math]::Round(([double]$drive.AvailableFreeSpace / 1GB), 2)
          free_percent = $freePercent
        }
      }
      if ($driveItems.Count -gt 0) {
        return @{
          disks = $driveItems
          min_free_percent = ($driveItems | Sort-Object free_percent | Select-Object -First 1).free_percent
        }
      }
    } catch {
    }
    return @{
      disks = @()
      min_free_percent = $null
    }
  }

  $items = @()
  foreach ($disk in $disks) {
    if (-not $disk.Size -or [double]$disk.Size -le 0) {
      continue
    }
    $freePercent = [math]::Round(([double]$disk.FreeSpace / [double]$disk.Size) * 100, 2)
    $items += @{
      name = $disk.DeviceID
      size_gb = [math]::Round(([double]$disk.Size / 1GB), 2)
      free_gb = [math]::Round(([double]$disk.FreeSpace / 1GB), 2)
      free_percent = $freePercent
    }
  }

  $minFree = $null
  if ($items.Count -gt 0) {
    $minFree = ($items | Sort-Object free_percent | Select-Object -First 1).free_percent
  }

  return @{
    disks = $items
    min_free_percent = $minFree
  }
}

function Get-InstalledSoftware {
  $registryPaths = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\*',
    'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\*'
  )
  $softwareByKey = @{}

  foreach ($path in $registryPaths) {
    $source = if ($path -like '*WOW6432Node*') { 'registry-32' } else { 'registry-64' }
    foreach ($item in @(Get-ItemProperty -Path $path -ErrorAction SilentlyContinue)) {
      $name = "$($item.DisplayName)".Trim()
      if (-not $name -or $item.SystemComponent -eq 1 -or "$($item.ReleaseType)" -match 'Update|Hotfix') {
        continue
      }
      $version = "$($item.DisplayVersion)".Trim()
      $publisher = "$($item.Publisher)".Trim()
      $key = "$name|$version|$publisher".ToLowerInvariant()
      if (-not $softwareByKey.ContainsKey($key)) {
        $softwareByKey[$key] = @{
          name = $name
          version = $version
          publisher = $publisher
          install_date = "$($item.InstallDate)".Trim()
          source = $source
        }
      }
    }
  }

  return @($softwareByKey.Values | Sort-Object name, version)
}

function Test-RebootRequired {
  $registryChecks = @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending',
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
  )
  foreach ($path in $registryChecks) {
    if (Test-Path $path) {
      return $true
    }
  }
  try {
    $sessionManager = Get-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\Session Manager' -Name PendingFileRenameOperations -ErrorAction Stop
    return $null -ne $sessionManager.PendingFileRenameOperations
  } catch {
    return $false
  }
}

function Get-WindowsUpdateSummary {
  $session = New-Object -ComObject 'Microsoft.Update.Session'
  $searcher = $session.CreateUpdateSearcher()
  $result = $searcher.Search("IsInstalled=0 and Type='Software' and IsHidden=0")
  return @{
    status = 'ok'
    pending_count = [int]$result.Updates.Count
    reboot_required = Test-RebootRequired
  }
}

function Get-BitLockerSummary {
  if (-not (Get-Command Get-BitLockerVolume -ErrorAction SilentlyContinue)) {
    return @{
      status = 'unknown'
      encryption_percentage = $null
      volumes = @()
      error = 'O comando Get-BitLockerVolume nao esta disponivel.'
    }
  }

  $volumes = @(Get-BitLockerVolume -ErrorAction Stop)
  $items = @()
  foreach ($volume in $volumes) {
    $items += @{
      mount_point = "$($volume.MountPoint)"
      volume_status = "$($volume.VolumeStatus)"
      protection_status = "$($volume.ProtectionStatus)"
      encryption_percentage = if ($null -ne $volume.EncryptionPercentage) { [int]$volume.EncryptionPercentage } else { $null }
    }
  }
  $systemVolume = $volumes | Where-Object { "$($_.MountPoint)".TrimEnd('\') -eq "$env:SystemDrive".TrimEnd('\') } | Select-Object -First 1
  if (-not $systemVolume) {
    return @{
      status = 'unknown'
      encryption_percentage = $null
      volumes = $items
      error = 'A unidade do Windows nao foi localizada no BitLocker.'
    }
  }

  $percentage = if ($null -ne $systemVolume.EncryptionPercentage) { [int]$systemVolume.EncryptionPercentage } else { $null }
  $protectionOn = "$($systemVolume.ProtectionStatus)" -match 'On|1'
  $fullyEncrypted = "$($systemVolume.VolumeStatus)" -match 'FullyEncrypted'
  $status = if ($protectionOn -and ($fullyEncrypted -or $percentage -eq 100)) {
    'protected'
  } elseif (($null -ne $percentage -and $percentage -gt 0) -or "$($systemVolume.VolumeStatus)" -match 'EncryptionInProgress') {
    'attention'
  } else {
    'unprotected'
  }
  return @{
    status = $status
    encryption_percentage = $percentage
    volumes = $items
  }
}

function Get-AntivirusSummary {
  $products = @()
  $defenderCollected = $false
  if (Get-Command Get-MpComputerStatus -ErrorAction SilentlyContinue) {
    try {
      $defender = Get-MpComputerStatus -ErrorAction Stop
      $enabled = [bool]$defender.AntivirusEnabled -and [bool]$defender.RealTimeProtectionEnabled
      $upToDate = -not [bool]$defender.AntivirusSignatureOutOfDate
      $products += @{
        name = 'Microsoft Defender Antivirus'
        enabled = $enabled
        up_to_date = $upToDate
        signature_age_days = if ($null -ne $defender.AntivirusSignatureAge) { [int]$defender.AntivirusSignatureAge } else { $null }
      }
      $defenderCollected = $true
    } catch {
    }
  }

  try {
    foreach ($product in @(Get-CimInstance -Namespace 'root/SecurityCenter2' -ClassName 'AntivirusProduct' -ErrorAction Stop)) {
      $name = "$($product.displayName)"
      if ($defenderCollected -and $name -match 'Defender') {
        continue
      }
      $state = '{0:x6}' -f [int]$product.productState
      $enabledCode = $state.Substring(2, 2)
      $signatureCode = $state.Substring(4, 2)
      $products += @{
        name = $name
        enabled = $enabledCode -in @('10', '11')
        up_to_date = $signatureCode -eq '00'
        signature_age_days = $null
      }
    }
  } catch {
  }

  if ($products.Count -eq 0) {
    return @{
      status = 'unknown'
      products = @()
      error = 'Nenhum provedor de antivirus respondeu ao coletor.'
    }
  }
  $protected = @($products | Where-Object { $_.enabled -and $_.up_to_date }).Count -gt 0
  $enabled = @($products | Where-Object { $_.enabled }).Count -gt 0
  return @{
    status = if ($protected) { 'protected' } elseif ($enabled) { 'attention' } else { 'unprotected' }
    products = $products
  }
}

function Test-InventoryDue {
  param(
    [string]$StatePath,
    [int]$IntervalHours,
    [bool]$Forced
  )
  if ($Forced -or -not (Test-Path -LiteralPath $StatePath)) {
    return $true
  }
  try {
    $state = Get-Content -LiteralPath $StatePath -Raw | ConvertFrom-Json
    $lastCollection = [DateTimeOffset]::Parse("$($state.last_inventory_at)")
    return ([DateTimeOffset]::UtcNow - $lastCollection).TotalHours -ge [math]::Max(1, $IntervalHours)
  } catch {
    return $true
  }
}

function Save-InventoryState {
  param([string]$StatePath)
  @{
    last_inventory_at = [DateTimeOffset]::UtcNow.ToString('o')
  } | ConvertTo-Json | Set-Content -LiteralPath $StatePath -Encoding UTF8
}

function Get-EndpointInventory {
  param([object]$OperatingSystem)

  $collectors = @{}
  $software = @()
  try {
    $software = @(Get-InstalledSoftware)
    $collectors.software = @{ status = 'ok'; count = $software.Count }
  } catch {
    $collectors.software = @{ status = 'error'; message = $_.Exception.Message }
  }

  try {
    $updates = Get-WindowsUpdateSummary
    $collectors.windows_updates = @{ status = 'ok' }
  } catch {
    $updates = @{ status = 'error'; pending_count = $null; reboot_required = Test-RebootRequired; error = $_.Exception.Message }
    $collectors.windows_updates = @{ status = 'error'; message = $_.Exception.Message }
  }

  try {
    $bitlocker = Get-BitLockerSummary
    $collectors.bitlocker = @{
      status = if ($bitlocker.status -eq 'unknown') { 'error' } else { 'ok' }
      message = "$($bitlocker.error)"
    }
  } catch {
    $bitlocker = @{ status = 'unknown'; encryption_percentage = $null; volumes = @(); error = $_.Exception.Message }
    $collectors.bitlocker = @{ status = 'error'; message = $_.Exception.Message }
  }

  try {
    $antivirus = Get-AntivirusSummary
    $collectors.antivirus = @{
      status = if ($antivirus.status -eq 'unknown') { 'error' } else { 'ok' }
      message = "$($antivirus.error)"
    }
  } catch {
    $antivirus = @{ status = 'unknown'; products = @(); error = $_.Exception.Message }
    $collectors.antivirus = @{ status = 'error'; message = $_.Exception.Message }
  }

  return @{
    schema_version = 1
    collected_at = (Get-Date).ToUniversalTime().ToString('o')
    operating_system = @{
      caption = if ($OperatingSystem) { "$($OperatingSystem.Caption)" } else { '' }
      version = if ($OperatingSystem) { "$($OperatingSystem.Version)" } else { '' }
      build = if ($OperatingSystem) { "$($OperatingSystem.BuildNumber)" } else { '' }
      architecture = if ($OperatingSystem) { "$($OperatingSystem.OSArchitecture)" } else { '' }
      last_boot_at = if ($OperatingSystem -and $OperatingSystem.LastBootUpTime) { ([datetime]$OperatingSystem.LastBootUpTime).ToString('o') } else { $null }
    }
    windows_updates = $updates
    bitlocker = $bitlocker
    antivirus = $antivirus
    software = $software
    collectors = $collectors
  }
}

function Build-TelemetryPayload {
  param(
    [string]$ResolvedAssetId,
    [string]$ResolvedServiceTag,
    [string]$ResolvedSerialNumber,
    [int]$ResolvedBatteryWarningPercent,
    [int]$ResolvedBatteryCriticalPercent,
    [int]$ResolvedDiskWarningFreePercent,
    [int]$ResolvedDiskCriticalFreePercent
  )

  $computer = Get-SafeCimInstance -ClassName 'Win32_ComputerSystem'
  $bios = Get-SafeCimInstance -ClassName 'Win32_BIOS'
  $os = Get-SafeCimInstance -ClassName 'Win32_OperatingSystem'
  $processor = Get-SafeCimInstance -ClassName 'Win32_Processor' | Select-Object -First 1
  $battery = Get-SafeCimInstance -ClassName 'Win32_Battery' | Select-Object -First 1
  $diskSummary = Get-DiskSummary

  $hostName = [System.Net.Dns]::GetHostName()
  $serial = if ($ResolvedSerialNumber) { $ResolvedSerialNumber } elseif ($bios -and $bios.SerialNumber) { "$($bios.SerialNumber)".Trim() } else { '' }
  $service = if ($ResolvedServiceTag) { $ResolvedServiceTag } else { $serial }
  $batteryLevel = $null
  if ($battery -and $null -ne $battery.EstimatedChargeRemaining) {
    $batteryLevel = [int]$battery.EstimatedChargeRemaining
  }

  $severity = 'info'
  $eventType = 'heartbeat'
  $messages = @()

  if ($null -ne $batteryLevel) {
    if ($batteryLevel -le $ResolvedBatteryCriticalPercent) {
      $severity = 'critical'
      $eventType = 'bateria_baixa'
      $messages += "Bateria critica em $batteryLevel%."
    } elseif ($batteryLevel -le $ResolvedBatteryWarningPercent -and $severity -ne 'critical') {
      $severity = 'warning'
      $eventType = 'bateria_baixa'
      $messages += "Bateria baixa em $batteryLevel%."
    }
  }

  if ($null -ne $diskSummary.min_free_percent) {
    if ($diskSummary.min_free_percent -le $ResolvedDiskCriticalFreePercent) {
      $severity = 'critical'
      $eventType = 'health_warning'
      $messages += "Disco com espaco critico: $($diskSummary.min_free_percent)% livre."
    } elseif ($diskSummary.min_free_percent -le $ResolvedDiskWarningFreePercent -and $severity -ne 'critical') {
      $severity = 'warning'
      $eventType = 'health_warning'
      $messages += "Disco com pouco espaco: $($diskSummary.min_free_percent)% livre."
    }
  }

  if ($messages.Count -eq 0) {
    $messages += "Heartbeat recebido de $hostName."
  }

  $totalMemoryMb = $null
  if ($computer -and $computer.TotalPhysicalMemory) {
    $totalMemoryMb = [math]::Round(([double]$computer.TotalPhysicalMemory / 1MB), 0)
  }

  $freeMemoryMb = $null
  if ($os -and $os.FreePhysicalMemory) {
    $freeMemoryMb = [math]::Round(([double]$os.FreePhysicalMemory / 1024), 0)
  }

  $lastBoot = $null
  if ($os -and $os.LastBootUpTime) {
    $lastBoot = ([datetime]$os.LastBootUpTime).ToString('o')
  }

  $loggedUser = ''
  if ($computer -and $computer.UserName) {
    $loggedUser = $computer.UserName
  } elseif ($env:USERNAME) {
    $loggedUser = if ($env:USERDOMAIN) { "$env:USERDOMAIN\$env:USERNAME" } else { $env:USERNAME }
  }

  $osCaption = if ($os -and $os.Caption) { $os.Caption } else { [System.Environment]::OSVersion.VersionString }
  $osVersion = if ($os -and $os.Version) { $os.Version } else { [System.Environment]::OSVersion.Version.ToString() }

  $device = @{
    id_patrimonio = $ResolvedAssetId
    service_tag = $service
    numero_serie = $serial
    serial = $serial
    event_type = $eventType
    severity = $severity
    message = ($messages -join ' ')
    battery_level = $batteryLevel
    battery_status = if ($battery) { $battery.BatteryStatus } else { $null }
    disk_free_percent = $diskSummary.min_free_percent
    disks = $diskSummary.disks
    cpu_load_percent = if ($processor) { $processor.LoadPercentage } else { $null }
    memory_total_mb = $totalMemoryMb
    memory_free_mb = $freeMemoryMb
    logged_user = $loggedUser
    os_caption = $osCaption
    os_version = $osVersion
    last_boot_at = $lastBoot
    collected_at = (Get-Date).ToUniversalTime().ToString('o')
  }

  if (Test-InventoryDue -StatePath $InventoryStatePath -IntervalHours $InventoryIntervalHours -Forced $ForceInventory.IsPresent) {
    $device.endpoint_inventory = Get-EndpointInventory -OperatingSystem $os
    Save-InventoryState -StatePath $InventoryStatePath
  }

  return @{
    host_name = $hostName
    ip = Get-PrimaryIPv4
    metadata = @{
      agent_name = 'itam-windows-agent'
      agent_version = '2026.3'
      machine_domain = if ($computer) { $computer.Domain } else { '' }
      manufacturer = if ($computer) { $computer.Manufacturer } else { '' }
      model = if ($computer) { $computer.Model } else { '' }
    }
    devices = @($device)
  }
}

function Send-Telemetry {
  param(
    [hashtable]$Payload,
    [string]$ResolvedBaseUrl,
    [string]$ResolvedAgentToken,
    [int]$ResolvedTimeoutSec
  )

  $url = $ResolvedBaseUrl.TrimEnd('/') + '/api/telemetria/ingestao/'
  $json = $Payload | ConvertTo-Json -Depth 12 -Compress
  if ($PrintPayload) {
    Write-Host $json
  }

  $timestamp = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds().ToString()
  $signedContent = [System.Text.Encoding]::UTF8.GetBytes("$timestamp`n$json")
  $hmac = New-Object System.Security.Cryptography.HMACSHA256
  try {
    $hmac.Key = [System.Text.Encoding]::UTF8.GetBytes($ResolvedAgentToken)
    $signature = [System.BitConverter]::ToString($hmac.ComputeHash($signedContent)).Replace('-', '').ToLowerInvariant()
  } finally {
    $hmac.Dispose()
  }
  $bodyBytes = [System.Text.Encoding]::UTF8.GetBytes($json)

  $headers = @{
    'X-ITAM-AGENT-TOKEN' = $ResolvedAgentToken
    'X-ITAM-AGENT-TIMESTAMP' = $timestamp
    'X-ITAM-AGENT-SIGNATURE' = "sha256=$signature"
  }

  $response = Invoke-RestMethod -Method Post -Uri $url -Headers $headers -ContentType 'application/json; charset=utf-8' -Body $bodyBytes -TimeoutSec $ResolvedTimeoutSec
  Write-Host "Telemetria enviada: processados=$($response.processados) inventarios=$($response.inventarios_endpoint) alertas=$($response.alertas) erros=$($response.erros.Count)"
}

$config = Read-AgentConfig -Path $ConfigPath
$BaseUrl = Get-ConfigValue -Config $config -Name 'BaseUrl' -CurrentValue $BaseUrl
$AgentToken = Get-ConfigValue -Config $config -Name 'AgentToken' -CurrentValue $AgentToken
$AssetId = Get-ConfigValue -Config $config -Name 'AssetId' -CurrentValue $AssetId
$ServiceTag = Get-ConfigValue -Config $config -Name 'ServiceTag' -CurrentValue $ServiceTag
$SerialNumber = Get-ConfigValue -Config $config -Name 'SerialNumber' -CurrentValue $SerialNumber
$TimeoutSec = [int](Get-ConfigValue -Config $config -Name 'TimeoutSec' -CurrentValue $TimeoutSec)
$BatteryWarningPercent = [int](Get-ConfigValue -Config $config -Name 'BatteryWarningPercent' -CurrentValue $BatteryWarningPercent)
$BatteryCriticalPercent = [int](Get-ConfigValue -Config $config -Name 'BatteryCriticalPercent' -CurrentValue $BatteryCriticalPercent)
$DiskWarningFreePercent = [int](Get-ConfigValue -Config $config -Name 'DiskWarningFreePercent' -CurrentValue $DiskWarningFreePercent)
$DiskCriticalFreePercent = [int](Get-ConfigValue -Config $config -Name 'DiskCriticalFreePercent' -CurrentValue $DiskCriticalFreePercent)
$InventoryIntervalHours = [int](Get-ConfigValue -Config $config -Name 'InventoryIntervalHours' -CurrentValue $InventoryIntervalHours)
$InventoryStatePath = Get-ConfigValue -Config $config -Name 'InventoryStatePath' -CurrentValue $InventoryStatePath
if (-not $InventoryStatePath) {
  $InventoryStatePath = Join-Path $PSScriptRoot 'itam-agent.state.json'
}

if (-not $BaseUrl) {
  throw 'BaseUrl nao foi informado.'
}
if (-not $AgentToken) {
  throw 'AgentToken nao foi informado.'
}
if (-not $AssetId -and -not $ServiceTag -and -not $SerialNumber) {
  Write-Warning 'Nenhum AssetId, ServiceTag ou SerialNumber foi informado. O backend so vai processar se encontrar o equipamento por identificador coletado automaticamente.'
}

do {
  $payload = Build-TelemetryPayload `
    -ResolvedAssetId $AssetId `
    -ResolvedServiceTag $ServiceTag `
    -ResolvedSerialNumber $SerialNumber `
    -ResolvedBatteryWarningPercent $BatteryWarningPercent `
    -ResolvedBatteryCriticalPercent $BatteryCriticalPercent `
    -ResolvedDiskWarningFreePercent $DiskWarningFreePercent `
    -ResolvedDiskCriticalFreePercent $DiskCriticalFreePercent

  Send-Telemetry -Payload $payload -ResolvedBaseUrl $BaseUrl -ResolvedAgentToken $AgentToken -ResolvedTimeoutSec $TimeoutSec

  if ($Loop) {
    Start-Sleep -Seconds $IntervalSeconds
  }
} while ($Loop)
