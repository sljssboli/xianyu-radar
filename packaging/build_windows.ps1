#requires -Version 5.1
<#
    构建 Windows 分发版：dist\XianyuRadar.exe

    用法（在项目根目录或任意目录执行均可）：
        powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
        powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -SkipTests
        powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Zip

    产物：
        dist\XianyuRadar.exe                 单文件可执行程序（双击直接收敛到系统托盘，无命令行窗口，自动打开浏览器）
        dist\XianyuRadar-Windows-x64.zip     加 -Zip 时生成的分发压缩包
#>
param(
    [switch]$SkipTests,
    [switch]$Zip,
    [string]$Version = "1.0.13"
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

Write-Host "==> 项目目录: $root" -ForegroundColor Cyan

Write-Host "==> 安装/校验构建依赖" -ForegroundColor Cyan
python -m pip install --disable-pip-version-check -q -r requirements-dev.txt

if (-not $SkipTests) {
    Write-Host "==> 运行测试" -ForegroundColor Cyan
    python -m pytest
    if ($LASTEXITCODE -ne 0) { throw "测试未通过，已中止打包" }
}

Write-Host "==> PyInstaller 打包中（单文件，首次可能需要 1~2 分钟）" -ForegroundColor Cyan
python -m PyInstaller --noconfirm --clean packaging\xianyu_radar.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller 打包失败" }

$exe = Join-Path $root "dist\XianyuRadar.exe"
if (-not (Test-Path $exe)) { throw "未找到打包产物: $exe" }
$sizeMb = [Math]::Round((Get-Item $exe).Length / 1MB, 1)
Write-Host "==> 打包完成: $exe ($sizeMb MB)" -ForegroundColor Green

if ($Zip) {
    $zipPath = Join-Path $root "dist\XianyuRadar-Windows-x64-v$Version.zip"
    if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
    $extDir = Join-Path $root "browser-extension"
    $zipItems = @($exe)
    if (Test-Path $extDir) { $zipItems += $extDir }
    Compress-Archive -Path $zipItems -DestinationPath $zipPath -CompressionLevel Optimal
    Write-Host "==> 分发压缩包: $zipPath (含 browser-extension 文件夹)" -ForegroundColor Green
}
