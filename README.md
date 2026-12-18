# Index-Translate 开箱即用本地翻译服务 (Windows)

一键安装，本机即享 OpenAI 兼容翻译接口 + 两个即用接入器（图形界面 / 命令行），内置便携 Python 运行时，**用户零配置**。

> 本项目是 [IndexTeam / Index-Translate](https://huggingface.co/collections/IndexTeam/index-translate)（Apache-2.0）的外围增强与分发包：
> 核心翻译模型与 `app/inference/llm/call_api.py` 来自上游；本仓库新增便携运行时封装、连接池代理、Windows 安装器与接入工具。详见 `third_party/THIRD_PARTY_NOTICES.md`。

## 一键安装

下载 `dist/Index-Translate-Setup-<版本>.exe`，双击下一步即可。安装到 `%LOCALAPPDATA%\Programs\IndexTranslate`，**无需管理员权限**、无需自行安装 Python 或 `pip install`。

安装器会自动：

- 释放 `app/`（上游源码 + 改造后的本地代理）与 `runtime/python/`（便携 Python 3.14.4 + tkinter）
- 启动本地代理并自检 `/v1/models`
- 在桌面 / 开始菜单创建「翻译图形界面」「命令行翻译」「启动/停止/自检服务」等入口
- 写入当前用户开机自启（可在安装时取消勾选）
- 把 `bin/` 加入当前用户 `PATH`，新开终端后可直接输入 `translate`
- 在 `%LOCALAPPDATA%\IndexTranslate` 生成 `welcome.txt` 与 `immersive-translate.json`

## 装完怎么用

### 1) 接入沉浸式翻译（Immersive Translate）

| 字段 | 值 |
|---|---|
| 翻译服务 | 自定义（OpenAI 兼容） |
| API URL | `http://127.0.0.1:8080/v1` |
| 模型 | `Index-Translate-35B-A3B` |
| API Key | `index`（任意非空即可） |

代理仅监听回环地址 `127.0.0.1`。若使用 TUN 类代理软件，请让 `127.0.0.1` 直连。

### 2) 推荐插件：纯净翻译（Pure Translate）

觉得沉浸式翻译太重？推荐 [纯净翻译 Pure Translate](https://github.com/Liu-Bot24/pure-translate)（MIT 开源）：
只专注网页翻译、无账号系统、支持自定义 OpenAI 兼容端点。填入与上面相同的配置即可：

| 字段 | 值 |
|---|---|
| API URL | `http://127.0.0.1:8080/v1`（若插件要求完整路径，用 `http://127.0.0.1:8080/v1/chat/completions`） |
| 模型 | `Index-Translate-35B-A3B` |
| API Key | `index`（任意非空即可） |

纯净翻译支持流式输出与译文缓存：长文 / 整页可用 35B + 流式，日常网页换成 9B 延迟更低。

### 3) 两个接入器

- **图形接入器** `tools/translator_ui.py`（tkinter）：输入文本一键翻译，可启停服务、复制/写入接入配置。
- **命令行接入器** `tools/translate_cli.py`：`translate "文本"` 或 `translate -t en "你好"`；不带参数双击进入交互式翻译。

### 4) 服务控制

```powershell
runtime\python\python.exe tools\itproxy.py status   # 状态
runtime\python\python.exe tools\itproxy.py start    # 启动（后台）
runtime\python\python.exe tools\itproxy.py stop     # 停止
runtime\python\python.exe tools\first_run.py init   # 首次初始化 + 自检
runtime\python\python.exe tools\translate_cli.py -t zh "Hello"
```

可用环境变量：`INDEX_TRANSLATE_PORT`（默认 8080）、`INDEX_TRANSLATE_DATA_DIR`（默认 `%LOCALAPPDATA%\IndexTranslate`）。

## 仓库结构

```
Index-Translate/
├─ app/                 上游 Index-Translate（Apache-2.0）＋改造后的 proxy_nogui.py
├─ runtime/python/      便携 Python 3.14.4 embeddable 运行时（含 tkinter 支持文件）
├─ tools/               itproxy.py(控制器) / translate_cli.py / translator_ui.py / first_run.py
├─ installer/           Inno Setup 6 脚本（IndexTranslate.iss）与 .bat/.vbs 启动器
├─ third_party/         第三方声明
├─ build.ps1            构建脚本（需先装 Inno Setup 6）
└─ dist/                构建产物 Index-Translate-Setup-<版本>.exe
```

## 从源码构建

环境：Windows 10/11 x64 + [Inno Setup 6](https://jrsoftware.org/isinfo.php)（`ISCC.exe` 在默认位置）。

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 -Version 1.0.0
```

构建产物输出到 `dist/Index-Translate-Setup-1.0.0.exe`。`runtime/python/` 是随仓库分发的便携运行时，
也可用 `python-3.14.4-embed-amd64.zip` 从 python.org 重新取得，并从同版本 CPython Windows 发行包补齐 tkinter 支持文件：`DLLs/_tkinter.pyd`、`DLLs/tcl86t.dll`、`DLLs/tk86t.dll`、`DLLs/zlib1.dll`、`tcl/` 目录、`Lib/tkinter/` 目录。

## 许可

- 本包装层与接入器：Apache License 2.0（`LICENSE`）
- 上游 Index-Translate：Apache License 2.0（`app/LICENSE`）
- 便携 Python 运行时：PSF License（`runtime/python/LICENSE.txt`）
