# Windows 试错版：汇率查看与换算

这是一个用于 Windows 11 上快速试错的桌面小工具：打开即可拉取并展示汇率，支持换算、搜索币种、手动刷新，并带离线缓存。

## 功能

- 启动自动拉取最新汇率（通常每日更新）
- 无网时自动使用上次缓存
- 选择基准币种与目标币种，输入金额即时换算
- 展示全部币种列表，支持搜索

## 数据源

- `open.er-api.com`（ExchangeRate-API 开放端点，无需 API Key）
- 示例：`https://open.er-api.com/v6/latest/USD`

## 运行（开发模式）

1. 安装 Python 3（建议 3.10+；你的系统若已能运行 `py -V` 就可以直接用）
2. 在本目录打开 PowerShell，执行：

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python .\exchange_rates_app.py
```

## 打包成 EXE（可双击运行）

在 PowerShell 里执行：

```powershell
.\build_exe.ps1
```

如果你的系统禁止运行脚本，可用下面方式执行（不改系统全局设置）：

```powershell
powershell -ExecutionPolicy Bypass -File .\build_exe.ps1
```

成功后会生成：

- `.\dist\ExchangeRatesTrial.exe`

## 缓存位置

缓存会写到当前用户的 `%APPDATA%` 下：

- `%APPDATA%\ExchangeRatesTrial\rates_cache.json`

