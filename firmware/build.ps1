# SDCC 4.5 build script for Windows (8 KB Flash, 0 B XRAM).
param(
    [string]$Sdcc = 'C:\Program Files\SDCC\bin\sdcc.exe',
    [switch]$Clean
)
$ErrorActionPreference = 'Stop'
$env:PATH = "C:\Program Files\SDCC\bin;$env:PATH"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$build = Join-Path $root 'build'
if ($Clean) {
    if (Test-Path $build) { Remove-Item -LiteralPath $build -Recurse -Force }
    exit 0
}
New-Item -ItemType Directory -Path $build -Force | Out-Null
$sources = @('main','timer','keypad','lcd1602','seg7','adc0832','i2c_eeprom','uart','as608','protocol','lock_core')
$flags = @('-mmcs51','--model-small','--std-c90','--opt-code-size','--max-allocs-per-node','50000','--Werror','--iram-size','256','--xram-size','0','--code-size','8192','--idata-loc','0x5d','--stack-size','64','--out-fmt-ihx')
$objects = @()
foreach ($name in $sources) {
    $src = Join-Path $root ($name + '.c')
    $obj = Join-Path $build ($name + '.rel')
    & $Sdcc @flags -c $src -o $obj
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    $objects += $obj
}
$target = Join-Path $build 'smartlock.ihx'
& $Sdcc @flags @objects -o $target
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Copy-Item -LiteralPath $target -Destination (Join-Path $build 'smartlock.hex') -Force
python (Join-Path $root '..\tests\size_report.py') (Join-Path $build 'smartlock.mem') (Join-Path $build 'smartlock.map') --max-code 8192
exit $LASTEXITCODE
