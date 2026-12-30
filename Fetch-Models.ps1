$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
Set-Location -LiteralPath $root
$base = 'https://raw.githubusercontent.com/dkaraush/tinyasr/c2e03f26442ab2e4b9e14c3919a85eede2f86d84/models/'
foreach ($line in Get-Content 'assets/models/SHA256SUMS') {
    $hash, $path = $line -split '\s+', 2
    if ((Test-Path -LiteralPath $path) -and ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -eq $hash)) { continue }
    $tmp = "$path.part"
    try {
        Write-Host "Downloading $path..."
        Invoke-WebRequest -UseBasicParsing -Uri ($base + [IO.Path]::GetFileName($path)) -OutFile $tmp
        if ((Get-FileHash -LiteralPath $tmp -Algorithm SHA256).Hash -ne $hash) { throw "Checksum mismatch: $path" }
        Move-Item -LiteralPath $tmp -Destination $path -Force
    } finally {
        if (Test-Path -LiteralPath $tmp) { Remove-Item -LiteralPath $tmp -Force }
    }
}
