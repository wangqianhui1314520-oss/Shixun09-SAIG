@echo off
chcp 65001>nul
setlocal
cd /d "%~dp0"
if not exist "models\siglip2\model.safetensors" goto needweights
if not exist "models\blip\pytorch_model.bin" goto needweights
if not exist "vision\models\mmproj-Qwen3VL-4B-Instruct-F16.gguf" goto needweights
if not exist "vision\models\Qwen3VL-4B-Instruct-Q4_K_M.gguf" goto needweights
if not exist "vision\models\grounding-dino-tiny\model.onnx" goto needweights
if not exist "runtime\Lib\site-packages\torch\lib\torch_cpu.dll" goto needweights
goto run
:needweights
echo.
echo 首次运行：缺少 GitHub 大文件（模型权重与运行库，共约 5.9 GB）。
echo 即将从本仓库 Releases 下载并逐个校验 SHA-256，请保持联网……
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\fetch_weights.ps1"
if errorlevel 1 (
  echo.
  echo 模型权重尚未就绪：请检查网络后重新双击本文件，或先运行「补全模型权重.cmd」。
  pause
  exit /b 1
)
:run
runtime\python.exe -I -B -X utf8 start.py %*
if errorlevel 1 pause