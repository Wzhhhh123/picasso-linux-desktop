# SSH ProxyCommand. Binary streams only on stdout. No unpaired shell.
$ErrorActionPreference='Stop'
$ports=@(Get-PnpDevice -PresentOnly -Class Ports | Where-Object {
    $_.InstanceId -like 'USB\VID_1D6B&PID_0104&MI_02\*' -and $_.Status -eq 'OK'
})
if ($ports.Count -ne 1 -or $ports[0].FriendlyName -notmatch '\((COM\d+)\)') {
    throw 'Expected one Picasso USB status port'
}
$Port=$Matches[1]
Add-Type -TypeDefinition @'
using System;
using System.IO;
using System.Threading;
public static class PicassoSerialBridge {
    static void Pump(Stream input, Stream output, ManualResetEvent done) {
        byte[] buf=new byte[4096];
        try {
            int n;
            while ((n=input.Read(buf,0,buf.Length))!=0) {
                output.Write(buf,0,n);
                output.Flush();
            }
        } catch (IOException) {} catch (ObjectDisposedException) {}
        finally { done.Set(); }
    }
    public static void Relay(Stream serial) {
        var done=new ManualResetEvent(false);
        Thread tx=new Thread(()=>Pump(Console.OpenStandardInput(),serial,done));
        Thread rx=new Thread(()=>Pump(serial,Console.OpenStandardOutput(),done));
        tx.IsBackground=rx.IsBackground=true;
        tx.Start(); rx.Start();
        done.WaitOne();
    }
}
'@
$usb=[IO.Ports.SerialPort]::new($Port,115200)
$usb.DtrEnable=$true
$usb.ReadTimeout=8000
$usb.WriteTimeout=8000
$usb.NewLine=[char]10
try {
    $usb.Open()
    $usb.DiscardInBuffer()
    # A previous nc bridge can still be draining. Send a harmless status
    # request until the command loop answers, then switch to the raw stream.
    $until=[DateTime]::UtcNow.AddSeconds(9)
    $info=''
    do {
        $usb.WriteLine('PICASSO-STATUS')
        Start-Sleep -Milliseconds 400
        $info+=$usb.ReadExisting()
        if ($info -match 'SSH running') { break }
    } while ([DateTime]::UtcNow -lt $until)
    if ($info -notmatch 'SSH running' -or $info -notmatch 'Redmi K30 5G / picasso Ubuntu Linux' -or
        $info -notmatch 'Active root: PICASSO_LINUX / Ubuntu ext4') {
        throw 'The installed Ubuntu serial server is not ready.'
    }
    $usb.WriteLine('PICASSO-SSH')
    $deadline=[DateTime]::UtcNow.AddSeconds(12)
    # Keep the SSH banner on the raw stream. ReadLine may prefetch binary data.
    $line=''
    while ($true) {
        $byte=$usb.BaseStream.ReadByte()
        if ($byte -eq 10) {
            if ($line.Trim() -eq 'BEGIN-SSH') {break}
            $line=''
        } elseif ($byte -ge 0) {$line+=[char]$byte} else {throw 'Serial disconnected'}
        if ($line.Length -gt 2048 -or [DateTime]::UtcNow -gt $deadline) {throw 'No SSH channel on USB serial'}
    }
    $usb.ReadTimeout=-1
    [PicassoSerialBridge]::Relay($usb.BaseStream)
} finally {$usb.Dispose()}
