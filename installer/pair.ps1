# Only the NCM/ACM composite USB gadget. Never look for LAN hosts.
param([switch]$NeedKey)
$ErrorActionPreference='Stop'
$net=@(Get-NetAdapter | Where-Object {
    $_.MacAddress -eq '02-00-00-00-00-01' -and $_.Status -eq 'Up' -and
    $_.PnPDeviceID -like 'USB\VID_1D6B&PID_0104*'
})
if ($net.Count -ne 1) { throw 'Expected one Picasso NCM adapter' }
Write-Output ('IFINDEX='+[int]$net[0].ifIndex)
if (!$NeedKey) { return }
$ports=@(Get-PnpDevice -PresentOnly -Class Ports | Where-Object {
    $_.InstanceId -like 'USB\VID_1D6B&PID_0104&MI_02\*' -and $_.Status -eq 'OK'
})
if ($ports.Count -ne 1 -or $ports[0].FriendlyName -notmatch '\((COM\d+)\)') {
    throw 'Expected one Picasso USB status port'
}
$port=[IO.Ports.SerialPort]::new($Matches[1],115200)
$port.DtrEnable=$true
$port.WriteTimeout=1800
$report=''
try {
    $port.Open()
    $port.DiscardInBuffer()
    for ($i=0;$i -lt 18;$i++) {
        $port.WriteLine('PICASSO-STATUS')
        Start-Sleep -Milliseconds 600
        $report+=$port.ReadExisting()
        if ($report -match 'SSH running' -and $report -match 'ssh-ed25519 ') { break }
    }
    Write-Output $report
} finally { $port.Dispose() }
