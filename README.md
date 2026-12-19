# Index-Translate 本地翻译引擎 (Windows)

网页翻译的本地引擎：一键安装后，本机即有 OpenAI 兼容翻译接口 `http://127.0.0.1:8080/v1`，附带**翻译控制台**（点击字段复制插件配置、状态与托盘）和可选命令行接入器；内置便携 Python 运行时，**用户零配置**。

> 本项目是 [IndexTeam / Index-Translate](https://huggingface.co/collections/IndexTeam/index-translate)（Apache-2.0）的外围增强与分发包：
> 核心翻译模型与 `app/inference/llm/call_api.py` 来自上游；本仓库新增便携运行时封装、连接池代理、Windows 安装器与接入工具。详见 `third_party/THIRD_PARTY_NOTICES.md`。

## 一键安装

从 [Releases](https://github.com/2025Bigeye/index-translate-windows/releases) 下载 `Index-Translate-Setup-<版本>.exe`，双击下一步即可。安装到 `%LOCALAPPDATA%\Programs\IndexTranslate`，**无需管理员权限**、无需自行安装 Python 或 `pip install`。

安装器会自动：

- 释放 `app/`（上游源码 + 改造后的本地代理）与 `runtime/python/`（便携 Python 3.14.4 + tkinter）
- 启动本地代理并自检 `/v1/models`
- 在开始菜单创建「翻译控制台」及服务启停/自检入口；桌面快捷方式（控制台、使用说明等）可在安装时选择
- 本地引擎与翻译控制台固定安装；命令行接入器（`translate` 命令、PATH）为可选附加组件
- 以纯文本 `README_INSTALL.txt` 提供使用说明（桌面「使用说明」快捷方式直接指向它，双击记事本打开）
- 写入当前用户开机自启（可在安装时取消勾选）
- 把 `bin/` 加入当前用户 `PATH`，新开终端后可直接输入 `translate`
- 在 `%LOCALAPPDATA%\IndexTranslate` 生成 `welcome.txt` 与 `immersive-translate.json`
- 安装完成后自动打开**翻译控制台**

## 装完怎么用

### 1) 推荐插件：纯净翻译（Pure Translate）

觉得沉浸式翻译太重？推荐 [纯净翻译 Pure Translate](https://github.com/Liu-Bot24/pure-translate)（MIT 开源）：
只专注网页翻译、无账号系统、支持自定义 OpenAI 兼容端点。**最省事的方式：打开「翻译控制台」，用鼠标单击「插件接入配置」里的字段即可复制**（API URL / API Key；单击「模型」行展开实时列表，再点一个模型即复制）。也可以直接填：

| 字段 | 值 |
|---|---|
| API URL | `http://127.0.0.1:8080/v1`（若插件要求完整路径，用 `http://127.0.0.1:8080/v1/chat/completions`） |
| 模型 | 由插件自动探测；或在控制台点击「模型」行实时读取后选择复制 |
| API Key | `index`（任意非空即可） |

纯净翻译支持流式输出与译文缓存。控制台不预设模型：长文 / 整页追求术语一致可用 `Index-Translate-35B-A3B`，日常网页换成 `Index-Translate-9B` 延迟更低。

> 协议一定要写小写 `http://`，不是 `https://`——本地引擎只监听回环 HTTP。若使用 TUN 类代理软件，请让 `127.0.0.1` 直连。

也可以使用沉浸式翻译（Immersive Translate）：翻译服务选择 **自定义（OpenAI 兼容）**，填入同样三项。

### 2) 翻译控制台（图形界面）

- **看状态 / 启停 / 自检**：顶部显示 ● 运行中 / ○ 未运行；操作时立即显示「启动中… / 停止中… / 自检中…」并禁用按钮，不再假卡。
- **逐字段点击复制**：API URL、API Key 行单击即复制；模型行单击展开、实时从 `/v1/models` 读取列表，点选一个即复制。复制后状态栏写明字段名，字段闪浅绿。
- **折叠区**：连通性测试（手动翻译一句话验证链路与质量）、常见问题、高级设置（修改服务端口，自动重启并同步更新复制区 URL）。
- **托盘常驻**：关闭窗口会询问是否收进托盘（可勾选「下次不再询问」）；托盘图标随状态切换绿点/灰点，右键：打开控制台 / 复制 API URL / 启动或停止服务 / 退出（并停止服务）。
- 若系统代理可能拦截本地连接，启动时会显示只读提醒（不自动修改系统代理设置）。

### 3) 两个接入器

- **图形接入器** `tools/translator_ui.py`（tkinter）：输入文本一键翻译，可启停服务、复制/写入接入配置。
- **命令行接入器** `tools/translate_cli.py`：`translate "文本"` 或 `translate -t en "你好"`；不带参数双击进入交互式翻译。

### 3) 服务控制

```powershell
runtime\python\python.exe tools\itproxy.py status   # 状态
runtime\python\python.exe tools\itproxy.py start    # 启动（后台）
runtime\python\python.exe tools\itproxy.py stop     # 停止
runtime\python\python.exe tools\first_run.py init   # 首次初始化 + 自检
runtime\python\python.exe tools\translate_cli.py -t zh "Hello"
```

可用环境变量：`INDEX_TRANSLATE_PORT`（默认 8080）、`INDEX_TRANSLATE_DATA_DIR`（默认 `%LOCALAPPDATA%\IndexTranslate`）。
也可在数据目录 `setting.txt` 写 `port=18080`，或在控制台「高级设置」修改（环境变量优先级最高）。

## 仓库结构

```
Index-Translate/
├─ app/                 上游 Index-Translate（Apache-2.0）＋改造后的 proxy_nogui.py
├─ runtime/python/      便携 Python 3.14.4 embeddable 运行时（含 tkinter 支持文件）
├─ tools/               itproxy.py(控制器) / translator_ui.py(控制台) / tray_win.py(托盘) / settings_store.py / translate_cli.py / first_run.py
├─ assets/icons/v2/     透明底 v2 图标母稿、多尺寸 ICO（含托盘双态）
├─ installer/           Inno Setup 6 脚本（IndexTranslate.iss）与 .bat/.vbs 启动器
├─ third_party/         第三方声明
├─ build.ps1            构建脚本（需先装 Inno Setup 6）
└─ dist/                本地构建产物（不入库，从 Releases 下载安装包）
```

## 从源码构建

环境：Windows 10/11 x64 + [Inno Setup 6](https://jrsoftware.org/isinfo.php)（`ISCC.exe` 在默认位置）。

```powershell
powershell -ExecutionPolicy Bypass -File build.ps1 -Version 1.1.0
```

构建产物默认输出到 `dist/Index-Translate-Setup-1.1.0.exe`（可用 `-OutDir` 指定输出目录）。`runtime/python/` 是随仓库分发的便携运行时，
也可用 `python-3.14.4-embed-amd64.zip` 从 python.org 重新取得，并从同版本 CPython Windows 发行包补齐 tkinter 支持文件：`DLLs/_tkinter.pyd`、`DLLs/tcl86t.dll`、`DLLs/tk86t.dll`、`DLLs/zlib1.dll`、`tcl/` 目录、`Lib/tkinter/` 目录。
托盘图标如需重建：`assets/icons/v2/build_ico.py` 需要 Pillow 与 `resvg-py`（仅构建期工具，运行时不需要）。

## 许可

- 本包装层与接入器：Apache License 2.0（`LICENSE`）
- 上游 Index-Translate：Apache License 2.0（`app/LICENSE`）
- 便携 Python 运行时：PSF License（`runtime/python/LICENSE.txt`）
