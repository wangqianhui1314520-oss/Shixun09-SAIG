# 视寻 AI · 09 竞赛版 —— 从 GitHub Releases 补全 6 个超出 GitHub 100 MB 单文件限制的运行文件
# 用法：双击 补全模型权重.cmd，或 powershell -NoProfile -ExecutionPolicy Bypass -File tools\fetch_weights.ps1
# 下载后逐项校验 SHA-256；Qwen3-VL 分两卷下载后自动合并、校验并删除分卷。只需执行一次，之后完全离线运行。
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root
$Repo = 'wangqianhui1314520-oss/Shixun09-SAIG'
$Tag  = 'v1.0.0'
$Base = "https://github.com/$Repo/releases/download/$Tag"

$Singles = @(
    @{ Path = 'models\siglip2\model.safetensors';                       Asset = 'siglip2-model.safetensors';             Sha = '612923381c76ec5a9bed335d1c48827e3f2e506ac31b044b63b2031fadee6a0b' },
    @{ Path = 'models\blip\pytorch_model.bin';                          Asset = 'blip-pytorch_model.bin';                Sha = '017fb3e7f4e125f13a8a4717f1402dbe0d0bb877474b4a203db13a4447b0227f' },
    @{ Path = 'vision\models\mmproj-Qwen3VL-4B-Instruct-F16.gguf';      Asset = 'mmproj-Qwen3VL-4B-Instruct-F16.gguf';    Sha = '256f3a43bd4205ffef48d6b92715e1e70b5b0e9aef06522584967513a9985331' },
    @{ Path = 'runtime\Lib\site-packages\torch\lib\torch_cpu.dll';      Asset = 'torch_cpu.dll';                         Sha = 'b50202e45b2cb984f09b3bd7592026ccf5a321ff71e8a6b1ae70dbe2f0105fe4' },
    @{ Path = 'vision\models\grounding-dino-tiny\model.onnx';           Asset = 'grounding-dino-tiny-model.onnx';         Sha = '70bf2d3310d1ae73769c96a71e00cbf2861eb33a1f4d97d84a108a7bf02c03c9' }
)
$QwenPath = 'vision\models\Qwen3VL-4B-Instruct-Q4_K_M.gguf'
$QwenSha  = '66358cb18bb6b3b1b6675aa412c7a88ef01d228f481184d13668e5201c730a0a'
$QwenParts = @('Qwen3VL-4B-Instruct-Q4_K_M.gguf.part1', 'Qwen3VL-4B-Instruct-Q4_K_M.gguf.part2')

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
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    if (Test-Path -LiteralPath $OutFile) { Remove-Item -LiteralPath $OutFile -Force }
    Invoke-WebRequest -Uri $Url -OutFile $OutFile -UseBasicParsing
}

try {
    Write-Host "视寻 AI · 09 竞赛版 —— 补全模型权重（来源：本仓库 GitHub Releases $Tag）"
    Write-Host ""

    foreach ($f in $Singles) {
        if (Test-File $f.Path $f.Sha) { Write-Host ("[已有] " + $f.Path); continue }
        $dest = Join-Path $Root $f.Path
        $dir = Split-Path -Parent $dest
        if (-not (Test-Path -LiteralPath $dir)) { New-Item -ItemType Directory -Path $dir -Force | Out-Null }
        $tmp = $dest + '.download'
        Write-Host ("[下载] " + $f.Path)
        Get-Remote ("$Base/" + $f.Asset) $tmp
        if (-not (Test-File $tmp $f.Sha)) {
            Remove-Item -LiteralPath $tmp -Force -ErrorAction SilentlyContinue
            throw ("SHA-256 校验失败：" + $f.Path + "，请重新运行本脚本")
        }
        Move-Item -LiteralPath $tmp -Destination $dest -Force
        Write-Host ("[完成] " + $f.Path)
    }

    $qdest = Join-Path $Root $QwenPath
    if (Test-File $qdest $QwenSha) {
        Write-Host ("[已有] " + $QwenPath)
    } else {
        $partFiles = @()
        foreach ($partName in $QwenParts) {
            $pf = Join-Path (Join-Path $Root 'vision\models') $partName
            $partFiles += $pf
            Write-Host ("[下载] " + $partName + "（Qwen3-VL 分卷）")
            Get-Remote ("$Base/" + $partName) $pf
        }
        Write-Host "  合并分卷并校验…"
        $joined = $qdest + '.joining'
        $out = [System.IO.File]::Create($joined)
        try {
            foreach ($pf in $partFiles) {
                $in = [System.IO.File]::OpenRead($pf)
                try { $in.CopyTo($out) } finally { $in.Close() }
            }
        } finally { $out.Close() }
        if (-not (Test-File $joined $QwenSha)) {
            Remove-Item -LiteralPath $joined -Force -ErrorAction SilentlyContinue
            throw "Qwen3-VL 权重合并后 SHA-256 校验失败，请重新运行本脚本"
        }
        Move-Item -LiteralPath $joined -Destination $qdest -Force
        foreach ($pf in $partFiles) { Remove-Item -LiteralPath $pf -Force -ErrorAction SilentlyContinue }
        Write-Host ("[完成] " + $QwenPath)
    }

    Write-Host ""
    Write-Host "全部模型权重已就绪。现在可以双击「一键启动.bat」开始使用。"
    exit 0
} catch {
    Write-Host ""
    Write-Host ("[错误] " + $_.Exception.Message) -ForegroundColor Red
    Write-Host "请检查网络连接后重新运行「补全模型权重.cmd」；已下载的文件会保留并续传。"
    exit 1
}