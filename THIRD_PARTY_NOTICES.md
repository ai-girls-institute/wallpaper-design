# 素材与依赖说明

角色为《鸣潮》莫宁，相关角色与游戏权益归各自权利人。场景为项目采用的 AI 辅助制作素材，经超分辨率处理后适配为 3440×1440。角色与画面不因仓库发布而被重新授予开源许可。

窗口 SVG、布局及网页动效随项目源码发布；本仓库尚未为项目原创源码指定独立开源许可证。

Oxanium 和 Rajdhani 字体采用 SIL Open Font License；对应许可原文保存在 `wallpaper/fonts/oxanium-OFL.txt` 和 `wallpaper/fonts/rajdhani-OFL.txt`。

可选 Python 兼容入口依赖 psutil、NumPy、CFFI 和 SoundCard。使用此入口时按 `telemetry/requirements.txt` 安装，各依赖适用自己的许可证。

Wallpaper Engine、HWiNFO、Alienware Command Center 和 NVIDIA 驱动由使用者按需另行安装。Python 兼容入口需要本地 Python 环境。

## v0.1.4 独立 EXE

独立采集器内含CPython3.12、Tcl/Tk及psutil5.9.8，使用PyInstaller6.22构建；对应许可与PyInstaller分发例外随EXE下载包附带。可执行程序不包含制作机器的安装目录、运行配置、读取密钥或传感器数据。
Windows PowerShell由操作系统提供；EXE内嵌本项目只读AWCC采集脚本。NVIDIA驱动、HWiNFO和Alienware相关软件由使用者自行提供。
