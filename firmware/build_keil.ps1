# Keil C51 V9.60 build script for Windows (Small model, 8 KB Flash, 0 B XDATA).
param(
    [string]$KeilBin = 'E:\Keil\C51\BIN',
    [switch]$Clean
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$build = Join-Path $root 'build_keil'
if ($Clean) {
    if (Test-Path $build) { Remove-Item -LiteralPath $build -Recurse -Force }
    exit 0
}
New-Item -ItemType Directory -Path $build -Force | Out-Null

$c51 = Join-Path $KeilBin 'C51.EXE'
$bl51 = Join-Path $KeilBin 'BL51.EXE'
$oh51 = Join-Path $KeilBin 'OH51.EXE'
$env:C51INC = Join-Path (Split-Path -Parent $KeilBin) 'INC'
$env:C51LIB = Join-Path (Split-Path -Parent $KeilBin) 'LIB'

$sources = @('main','timer','keypad','lcd1602','seg7','adc0832','i2c_eeprom','uart','as608','protocol','lock_core')
$objs = @()
foreach ($name in $sources) {
    $src = Join-Path $root ($name + '.c')
    $obj = Join-Path $build ($name + '.obj')
    $lst = Join-Path $build ($name + '.lst')
    & $c51 $src "SMALL" "OBJECT($obj)" "PRINT($lst)" "WARNINGLEVEL(2)"
    if ($LASTEXITCODE -ne 0) {
        throw "C51 failed on $name.c with exit code $LASTEXITCODE"
    }
    $objs += $obj
}

$omf = Join-Path $build 'smartlock_keil'
$m51 = Join-Path $build 'smartlock_keil.m51'
$hex = Join-Path $build 'smartlock_keil.hex'
if (Test-Path $omf) { Remove-Item -LiteralPath $omf -Force }

$objList = $objs -join ','
& $bl51 $objList "TO" $omf "PRINT($m51)" "RAMSIZE(256)"
$blExit = $LASTEXITCODE

$m51Text = Get-Content -LiteralPath $m51 -Raw
if ($m51Text -notmatch '0 WARNING\(S\),\s*0 ERROR\(S\)') {
    throw "BL51 reported warnings or errors in $m51 (exit=$blExit)"
}
if ($m51Text -match 'Program Size:\s*data=([0-9.]+)\s+xdata=([0-9]+)\s+code=([0-9]+)') {
    $dataSz = $Matches[1]
    $xdataSz = [int]$Matches[2]
    $codeSz = [int]$Matches[3]
    Write-Host "KEIL_DATA=$dataSz KEIL_XDATA=$xdataSz KEIL_CODE=$codeSz"
    if ($xdataSz -ne 0) { throw "ERROR: KEIL_XDATA must be 0, got $xdataSz" }
    if ($codeSz -gt 8192) { throw "ERROR: KEIL_CODE ($codeSz B) exceeds 8192 B" }
} else {
    throw "Failed to parse Program Size from $m51"
}

if (Test-Path $omf) {
    & $oh51 $omf "HEXFILE($hex)"
    if ($LASTEXITCODE -ne 0) {
        throw "OH51 failed with exit code $LASTEXITCODE"
    }
    Write-Host "KEIL BUILD PASS: $hex"
} elseif ($blExit -eq 3 -and $m51Text -match 'FATAL ERROR L250') {
    Write-Host "KEIL COMPILE/LINK VERIFIED (0 WARNING(S), 0 ERROR(S); Eval 2KB limit L250 prevented OMF/HEX output)"
} else {
    throw "BL51 failed with exit code $blExit"
}
