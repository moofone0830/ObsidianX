rule EICAR_Standard_Test_File
{
    meta:
        description = "Detects the standard EICAR anti-virus test file"
        severity = "high"
        category = "test-signature"
    strings:
        $eicar = { 58 35 4F 21 50 25 40 41 50 5B 34 5C 50 5A 58 35 34 28 50 5E 29 37 43 43 29 37 7D 24 45 49 43 41 52 2D 53 54 41 4E 44 41 52 44 2D 41 4E 54 49 56 49 52 55 53 2D 54 45 53 54 2D 46 49 4C 45 21 24 48 2B 48 2A }
    condition:
        $eicar
}

rule Suspicious_Encoded_PowerShell
{
    meta:
        description = "Detects obfuscated or hidden PowerShell execution patterns"
        severity = "medium"
        category = "heuristic-script"
    strings:
        $ps = "powershell" nocase
        $enc1 = "-EncodedCommand" nocase
        $enc2 = " -enc " nocase
        $hidden = "-WindowStyle Hidden" nocase
        $bypass = "-ExecutionPolicy Bypass" nocase
    condition:
        $ps and ($enc1 or $enc2) and ($hidden or $bypass)
}

rule Suspicious_Web_Download_And_Execute
{
    meta:
        description = "Detects batch or script patterns downloading and executing payloads"
        severity = "medium"
        category = "heuristic-script"
    strings:
        $certutil = "certutil" nocase
        $urlcache = "-urlcache" nocase
        $bits = "bitsadmin" nocase
        $transfer = "/transfer" nocase
        $iex1 = "Invoke-Expression" nocase
        $iex2 = "DownloadString" nocase
    condition:
        ($certutil and $urlcache) or ($bits and $transfer) or ($iex1 and $iex2)
}
