# 视寻 AI · 09 —— 从本仓库 GitHub Releases 补全 3 个超出 GitHub 单文件 100 MiB 限制的运行文件
# 用法：双击 补全模型权重.cmd，或 powershell -NoProfile -ExecutionPolicy Bypass -File tools\fetch_weights.ps1
# 下载后逐项校验 SHA-256。只需执行一次，之后完全离线运行。
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Repo = 'wangqianhui1314520-oss/Shixun09-SAIG'
$Tag  = 'v1.0.0'
$Base = "https://github.com/$Repo/releases/download/$Tag"

$Files = @(
    @{ Path = 'models\siglip2\model.safetensors';                  Asset = 'siglip2-model.safetensors';  Sha = '612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b' },
    @{ Path = 'models\blip\pytorch_model.bin';                     Asset = 'blip-pytorch_model.bin';     Sha = '017fb3e7f4e125f13a8a4717f1402dbe0d0bb877474b4a203db13a4447b0227f' },
    @{ Path = 'runtime\Lib\site-packages\torch\lib\torch_cpu.dll'; Asset = 'torch_cpu.dll';              Sha = 'b50202e45b2cb984f09b3bd7592026ccf5a321ff71e8a6b1ae70dbe2f0105fe4' }
)

function Get-Sha256([string]$Path) {
    return (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
}

function Test-File([string]$Path, [string]$Sha) {
    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) { return $false }
    try { return ((Get-Sha256 $Path) -eq $Sha) } catch { return $false }
}

function Get-Remote([string]$Url, [string]$OutFile) {
    $curl = Get-Command curl.exe -ErrorAction SilentlyContinue
    if ($curl) {
        for ($attempt = 1; $attempt -le 3; $attempt++) {
            $a = @('-L', '--fail', '--retry', '3', '--retry-delay', '3', '--connect-timeout', '30', '-o', $OutFile)
            if (Test-Path -LiteralPath $OutFile) { $a += @('-C', '-') }
            $a += $Url
            & $curl.Source @a
            if ($LASTEXITCODE -eq 0) { return }
            if ($LASTEXITCODE -eq 33) { Remove-Item -LiteralPath $OutFile -Force -ErrorAction SilentlyContinue }
            Write-Host ("  第 $attempt 次下载未完成 (curl exit $LASTEXITCODE)，重试…")
            Start-Sleep -Seconds 2
        }
        throw "下载失败：$Url"
    }
    Invoke-WebRequest -UseBasicParsing -Uri $Url -OutFile $OutFile
}

$failed = 0
foreach ($f in $Files) {
    $target = Join-Path $Root $f.Path
    if (Test-File $target $f.Sha) { Write-Host ("已存在且校验通过：" + $f.Path); continue }
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $target) | Out-Null
    $tmp = "$target.part"
    Write-Host ("下载 " + $f.Asset + " → " + $f.Path)
    try {
        Get-Remote "$Base/$($f.Asset)" $tmp
        if (-not (Test-File $tmp $f.Sha)) { throw "SHA-256 校验不一致" }
        Move-Item -LiteralPath $tmp -Destination $target -Force
        Write-Host "  完成，校验通过。"
    } catch {
        Write-Host ("  失败：" + $_.Exception.Message)
        $failed++
    }
}
if ($failed) { Write-Host "有 $failed 个文件未补齐，请检查网络后重试。"; exit 1 }
Write-Host "全部模型权重已就绪，可双击 一键启动.bat 离线运行。"