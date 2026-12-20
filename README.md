# 莫宁 · 星海观测室

**Wallpaper Engine 网页壁纸 · v0.1.4 · 3440×1440**

莫宁身边的 14 个悬浮面板显示电脑状态，声痕随音乐起伏。移动鼠标时，画面与远近面板轻微错位。指针移入面板，面板会停稳并提亮。

[**创意工坊订阅**](https://steamcommunity.com/sharedfiles/filedetails/?id=3817553402) · [**下载采集器 EXE（Windows 64 位）**](https://github.com/ai-girls-institute/wallpaper-design/releases/download/v0.1.4/Mornye-Telemetry-v0.1.4-win64.zip) · [完整发行包](https://github.com/ai-girls-institute/wallpaper-design/releases/download/v0.1.4/Mornye-Observatory-v0.1.4.zip) · [安装指南](docs/INSTALL.md)

![莫宁星海观测室的声痕、音乐响应、浮动与悬停演示](docs/media/observatory-demo-v0.1.1.gif)

*演示来自 v0.1.1，采用模拟读数和音频，未展示后续加入的视差。8 秒循环，1032×432，15 fps。*

## v0.1.4 降低后台占用

硬件采集跟随壁纸的更新档位。网页停止请求约 3.5 秒后，采集器会暂停硬件查询并释放 GPU 采集接口。重新显示壁纸时自动恢复。网速在取得两个有效样本后显示。

- **网速** 只需日常读取选定网卡，程序定期刷新网卡列表。
- **温度** 新版 Alienware 助手会缓存设备信息，平时读取选定温度。打开来源设置可查看完整列表。
- **启动** 支持登录后自动运行，关闭窗口可收进托盘，双击托盘图标恢复。

## 开始使用

1. 订阅并应用壁纸，或从完整包导入 `wallpaper/index.html`。共 28 项可调属性，包括视差、悬停、浮动、亮度、窗口显隐和更新速度。GitHub 发布不会自动更新 Steam 创意工坊。
2. 时钟、音乐和动效可直接使用。音乐来自 Wallpaper Engine 原生音频。需要硬件数据时再解压采集器 ZIP，双击 `Mornye-Telemetry.exe`。完整包已经包含相同的程序。
3. 选定实际使用的壁纸目录，点击“配置并启动”，重新加载壁纸。通过“打开来源设置”选择网卡和温度来源。
4. GPU 数据使用 NVIDIA 接口。CPU 温度可接入支持的 Alienware 接口或 HWiNFO CSV 日志。缺失或过期的读数显示“—”。

**升级提醒** 已启用自动启动的用户，请退出旧版后用新版重新启用登录启动。早期 Python 采集器和 EXE 各有独立的启动方式，请检查是否重复运行。详见[升级步骤](docs/INSTALL.md#升级与自动启动)。

[完整安装指南](docs/INSTALL.md) · [版本记录](CHANGELOG.md) · [构建与验证](companion/README.md) · [素材与依赖许可](THIRD_PARTY_NOTICES.md)
