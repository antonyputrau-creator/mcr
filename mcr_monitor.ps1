$RouterIP  = "192.168.223.1"
$User      = "Servermedia789789"
$AuthPass  = "Hte789789"
$PrivPass  = "Hte789789"
$ExePath   = "C:\MCR-SNMP\snmpwalk.exe"

Write-Host "Mulai Monitoring MCR System (Turbo Mode)..." -ForegroundColor Green

function Get-SnmpVal ($oid) {
    $out = & $ExePath -r:$RouterIP -v:3 -sn:$User -ap:SHA -aw:$AuthPass -pp:AES128 -pw:$PrivPass "-os:$oid"
    foreach ($line in $out) {
        if ($line -match "Value=\s*([0-9a-fA-FxX]+)") {
            $valStr = $matches[1]
            if ($valStr.StartsWith("0x") -or $valStr.StartsWith("0X")) {
                return [Convert]::ToInt64($valStr, 16)
            } else {
                return [int64]$valStr
            }
        }
    }
    return $null
}

$Oids = @{
    "wan1" = @{ In = ".1.3.6.1.2.1.31.1.1.1.6.8"; Out = ".1.3.6.1.2.1.31.1.1.1.10.8"; File = "C:\MCR-SNMP\wan1.txt" }
    "wan2" = @{ In = ".1.3.6.1.2.1.31.1.1.1.6.7"; Out = ".1.3.6.1.2.1.31.1.1.1.10.7"; File = "C:\MCR-SNMP\wan2.txt" }
    "wan3" = @{ In = ".1.3.6.1.2.1.31.1.1.1.6.6"; Out = ".1.3.6.1.2.1.31.1.1.1.10.6"; File = "C:\MCR-SNMP\wan3.txt" }
}

$PrevData = @{}
$PrevTime = [DateTime]::Now

foreach ($wan in $Oids.Keys) {
    $vIn  = Get-SnmpVal $Oids[$wan].In
    $vOut = Get-SnmpVal $Oids[$wan].Out
    if ($vIn -ne $null -and $vOut -ne $null) {
        $PrevData[$wan] = @{ In = $vIn; Out = $vOut }
    }
}

Write-Host "[TURBO] Pembaruan data file teks dipercepat (Interval ~0.3 detik)..." -ForegroundColor Green

while ($true) {
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $CurrTime = [DateTime]::Now
    $TimeDiff = ($CurrTime - $PrevTime).TotalSeconds

    foreach ($wan in $Oids.Keys) {
        if (-not $PrevData.ContainsKey($wan)) { continue }

        $cIn  = Get-SnmpVal $Oids[$wan].In
        $cOut = Get-SnmpVal $Oids[$wan].Out

        if ($cIn -ne $null -and $cOut -ne $null) {
            $pIn  = $PrevData[$wan].In
            $pOut = $PrevData[$wan].Out

            $inDiff  = if ($cIn -ge $pIn) { $cIn - $pIn } else { ([uint64]::MaxValue - $pIn) + $cIn }
            $outDiff = if ($cOut -ge $pOut) { $cOut - $pOut } else { ([uint64]::MaxValue - $pOut) + $cOut }

            # Hindari pembagian dengan 0 jika waktu terlalu singkat
            if ($TimeDiff -gt 0) {
                $dl = [Math]::Round((($inDiff * 8) / $TimeDiff) / 1000000, 2)
                $ul = [Math]::Round((($outDiff * 8) / $TimeDiff) / 1000000, 2)

                $text = "D: ${dl} | U: ${ul} Mbps"
                Set-Content -Path $Oids[$wan].File -Value $text -Encoding UTF8
                
                # Tampilkan di console jika ada aktivitas trafik di atas 0.1 Mbps
                if ($dl -gt 0.1 -or $ul -gt 0.1) {
                    Write-Host "[$wan] $text" -ForegroundColor Yellow
                }
            }
            $PrevData[$wan] = @{ In = $cIn; Out = $cOut }
        }
    }
    $PrevTime = $CurrTime
    
    # Jeda mikro agar CPU tidak 100% tapi tetap responsif
    $sw.Stop()
    $sleepTime = 300 - $sw.ElapsedMilliseconds
    if ($sleepTime -gt 0) {
        Start-Sleep -Milliseconds $sleepTime
    }
}
