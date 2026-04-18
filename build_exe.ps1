$ErrorActionPreference = "Stop"

# 无论从哪个目录执行，都固定到脚本所在文件夹（避免中文路径 / 当前目录不对）
Set-Location -LiteralPath $PSScriptRoot

$Src = ".\exchange_rates_app.py"
if (!(Test-Path -LiteralPath $Src)) {
  throw "Source not found: $Src"
}
$m = Select-String -LiteralPath $Src -Pattern 'APP_BUILD_TAG\s*=\s*"(.+)"' | Select-Object -First 1
if ($null -eq $m) {
  throw "Could not read APP_BUILD_TAG from $Src"
}
$BuildTag = $m.Matches.Groups[1].Value
Write-Host "Source APP_BUILD_TAG: $BuildTag"
Write-Host "After build, the EXE window title should contain: [$BuildTag]"
Write-Host "If your running EXE shows an older tag, you are not running the latest build."
Write-Host ""

$MirrorIndex = "https://pypi.tuna.tsinghua.edu.cn/simple"
$MirrorHost  = "pypi.tuna.tsinghua.edu.cn"

$VenvPython = ".\\.venv\\Scripts\\python.exe"

function New-Venv {
  if (Test-Path ".\\.venv") {
    Remove-Item -Recurse -Force ".\\.venv"
  }
  py -m venv .venv
  if (!(Test-Path $VenvPython)) {
    throw "Virtualenv python not found after creation: $VenvPython"
  }
  & $VenvPython -m ensurepip --upgrade | Out-Null
}

if (!(Test-Path $VenvPython)) {
  New-Venv
}

try {
  & $VenvPython -m pip --version | Out-Null
} catch {
  New-Venv
}

try {
  & $VenvPython -m pip install pyinstaller -i $MirrorIndex --trusted-host $MirrorHost
} catch {
  # If the venv pip got into a broken state, recreate once and retry.
  New-Venv
  & $VenvPython -m pip install pyinstaller -i $MirrorIndex --trusted-host $MirrorHost
}

# News images: allow JPEG/PNG resize via Pillow
try {
  & $VenvPython -m pip install pillow -i $MirrorIndex --trusted-host $MirrorHost
} catch {
  & $VenvPython -m pip install pillow -i $MirrorIndex --trusted-host $MirrorHost
}

$PyInstaller = ".\\.venv\\Scripts\\pyinstaller.exe"
if (!(Test-Path $PyInstaller)) {
  throw "PyInstaller not found: $PyInstaller"
}

$OutExe = ".\\dist\\ExchangeRatesTrial.exe"
# If the app is running, the EXE may be locked (WinError 5). Stop it first.
Get-Process ExchangeRatesTrial -ErrorAction SilentlyContinue | Stop-Process -Force

if (Test-Path $OutExe) {
  # Retry a few times in case antivirus/file indexer holds the lock briefly.
  for ($i = 0; $i -lt 5; $i++) {
    try {
      Remove-Item -Force $OutExe
      break
    } catch {
      Start-Sleep -Milliseconds 400
    }
  }
}

$PyArgs = @(
  "--noconsole",
  "--onefile",
  "--name", "ExchangeRatesTrial",
  ".\\exchange_rates_app.py"
)

& $PyInstaller @PyArgs

# 根目录再放一份，方便不进 dist 文件夹也能双击到最新版
if (Test-Path $OutExe) {
  Copy-Item -LiteralPath $OutExe -Destination ".\\ExchangeRatesTrial.exe" -Force
}

Write-Host ""
Write-Host "Build done. EXE at: dist\\ExchangeRatesTrial.exe"
Write-Host "Also copied to: .\\ExchangeRatesTrial.exe"

