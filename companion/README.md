# Windows x64 采集器 v0.1.4

使用者可直接下载 [Windows x64 安装包](https://github.com/ai-girls-institute/wallpaper-design/releases/download/v0.1.4/Mornye-Telemetry-v0.1.4-win64.zip)，解压后运行 EXE。首次安装和从旧版迁移见[使用说明](../docs/INSTALL.md)。

## 构建

在仓库根目录用带 Tcl/Tk 的 64 位 Python 3.12 建立环境。以下命令使用 PowerShell。

```powershell
python -m venv companion/.build-env
$python = (Resolve-Path companion/.build-env/Scripts/python.exe).Path
& $python -m pip install -r companion/build-requirements.txt
./companion/build.ps1 -Python $python
```

输出文件为 `companion/dist/Mornye-Telemetry.exe`。构建脚本会准备所需的 PowerShell 资源，生成内置助手、安装器和登录任务的完整性摘要。自行修改辅助脚本后，运行 `prepare-resources.py` 或重新构建再测试。

## 按需采集

- 壁纸的 `GET /api/v1/snapshot` 可传 `intervalMs`，支持 250、500、1000 三个值。旧版壁纸省略该参数时，采集器按带密钥的请求间隔估计档位。多个页面共享最近 3.5 秒内的最快档。
- 停止请求后，采集线程等待唤醒，并释放 GPU 接口。再次请求时重新建立 CPU、网速和历史基线。累计流量仍按同一网卡会话统计。查看 `/api/v1/info` 的 `sampling` 字段不会唤醒采样。
- 正常情况下每 10 秒更新一次网卡列表，其余采样使用 Windows IP Helper 只读选定接口。接口消失时重新发现。手动选择的网卡未恢复前显示缺失。
- 配置页从本机同源地址请求 `?view=settings` 时读取完整温度和风扇信息。日常只查询选定的温度。固件读取器缓存硬件清单，按需重新发现设备。普通 EXE 与受保护助手分开运行，首次安装受保护任务需要用户通过 Windows 的管理员提示。
- 独立 EXE 仅负责硬件，音乐由 Wallpaper Engine 原生音频提供。

## 验证

在仓库根目录运行下列命令。Node.js 18 或更新版本可运行网页逻辑测试。原生托盘事件测试需要交互式 Windows 会话。测试使用临时配置、回环端口和模拟温度接口，部分测试读取本机硬件，不注册真实任务。

```powershell
& $python -B -m unittest discover -s companion/tests -v
& $python -B companion/checks/telemetry_regressions.py --source companion --temp-root companion/build/check-temp
& $python -B companion/checks/telemetry_regressions.py --source telemetry --temp-root companion/build/check-temp
& $python -B checks/test_efficiency.py
& $python -B checks/test_thermal.py
node checks/test-web.cjs
node companion/tests/test-source-page.cjs
```

## Python 兼容入口

完整源码中的 `telemetry/` 复用同级 `companion/` 的硬件采集实现。请保留这两个目录的相对位置。使用旧入口时，在原有虚拟环境中按 `telemetry/requirements.txt` 准备依赖。用 `setup-telemetry.ps1` 绑定目录后，通过 `telemetry/start-live.ps1` 启动。旧的本地音频回环仅在收到音频请求时启动，结束请求后会释放播放设备。

同一份壁纸请选用一种采集方式。切换到 EXE 前请检查旧 Python 登录任务，避免它在下次登录时再次运行。
