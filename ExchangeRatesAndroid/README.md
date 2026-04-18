# 汇率试错 · Android

与桌面目录 `..\exchange_rates_app.py` / `ExchangeRatesTrial.exe` **并行**的 Android 客户端：同一套数据源（Frankfurter、open.er-api）与 RSS 聚合、「走势推演」启发式逻辑。

## 环境

- Android Studio Ladybug 2024.x 或以上（自带 JDK 17）
- 用 **File → Open** 打开本文件夹 `ExchangeRatesAndroid`，等待 Gradle Sync
- 若没有 `gradlew`，在 Studio 内 **Build → Make Project** 即可；或在项目根目录执行 `gradle wrapper` 生成脚本后再命令行 `./gradlew assembleDebug`

## 运行

1. 连接真机或启动模拟器（需联网）
2. **Run** 运行 `app` → 包名 `com.exchangerates.trial`

## 功能概要

| 页面 | 说明 |
|------|------|
| 换算与走势 | 货币选择、金额互算、Frankfurter 走势区间、简易折线图 |
| 财经资讯 | 与 Windows 版同源多路 RSS，点击标题用浏览器打开 |
| 走势推演 | 标题语境 + 锚定价情景区间（与桌面版一致的非投资建议提示） |

## 与 Windows 版关系

- **不修改** 上级目录中原有 `exchange_rates_app.py` / 打包脚本；所有新文件在 `ExchangeRatesAndroid/` 下。
- 若需发布 APK：Android Studio **Build → Build Bundle(s) / APK(s) → Build APK(s)**。
