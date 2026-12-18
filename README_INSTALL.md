# Index-Translate 本地翻译服务 — 安装与接入指南

装完即用：安装器自带便携 Python 运行时，无需另行安装或配置 Python、无需 `pip install`。

## 安装

1. 双击 `Index-Translate-Setup-<版本>.exe`
2. 一路下一步（默认安装到 `%LOCALAPPDATA%\Programs\IndexTranslate`，**不需要管理员权限**）
3. 安装完成时自动：启动本地服务 → 自检翻译接口 → 生成说明 `welcome.txt`

## 安装后你得到什么

| 组件 | 位置 | 作用 |
|---|---|---|
| 本地翻译服务 | `http://127.0.0.1:8080/v1` | OpenAI 兼容接口，仅监听本机回环 |
| 翻译图形界面 | 开始菜单 / 桌面「翻译图形界面」 | 输入文字一键翻译；启动/停止服务；复制接入配置 |
| 命令行翻译 | 开始菜单 / 桌面「命令行翻译」或 `translate "文本"` | 交互式或参数式命令行翻译 |
| 接入配置 | 数据目录 `%LOCALAPPDATA%\IndexTranslate\immersive-translate.json` | 沉浸式翻译等客户端的连接参数 |
| 开机自启 | 当前用户 `Run` 注册表项 | 登录后自动启动服务（可选，默认勾选） |

## 接入沉浸式翻译（Immersive Translate）

在沉浸式翻译设置 → 翻译服务 → 选择 **自定义 (OpenAI 兼容)**，填入：

| 字段 | 值 |
|---|---|
| API URL | `http://127.0.0.1:8080/v1` |
| 模型 (Model) | `Index-Translate-35B-A3B` |
| API Key | `index`（任意非空字符串，本地代理不校验） |

> 提示：若开启了 Clash / v2rayN 等 TUN 模式，请将 `127.0.0.1` 加入直连白名单，避免本地请求被劫持。

## 接入器

### 1) 图形界面（tkinter）

- 开始菜单 → **翻译图形界面**
- 选择目标语言（zh / en / ja / ko / …），输入文本点「翻译」
- 右侧可「启动服务 / 停止服务 / 自检翻译」，并**复制接入配置**或**写入配置文件**

### 2) 命令行翻译

```bat
rem 从任意终端，或开始菜单「命令行翻译」
translate "That's called PTSD, anon."
translate -t en "你好，世界"
translate -t ja -s zh "今天天气真好"
type article.txt | translate -t zh
```

参数：`-t/--target` 目标语言（默认 zh）、`-s/--source` 源语言（默认 auto）、
`-i/--instruction` 附加翻译约束、`-m/--model` 模型（默认 `Index-Translate-35B-A3B`）、
`--no-autostart` 代理未运行时不自动启动。

### 3) 配置生成器

- 开始菜单 → **写入沉浸式翻译配置**：生成 `%LOCALAPPDATA%\IndexTranslate\immersive-translate.json`
- 「打开数据目录」可查看该文件、`welcome.txt`、`proxy.log`、`translation.log`

## 服务管理

- 启动：开始菜单「启动翻译服务」或 `runtime\python\python.exe tools\first_run.py init`
- 停止：开始菜单「停止翻译服务」或 `runtime\python\python.exe tools\itproxy.py stop`
- 状态：`runtime\python\python.exe tools\itproxy.py status`
- 自检：开始菜单「自检服务状态」（会做一次真实翻译请求）
- 数据目录：`%LOCALAPPDATA%\IndexTranslate`（日志、配置、welcome.txt；升级/卸载不会删除）
- 修改日志摘要长度：编辑数据目录下的 `setting.txt`（`limit=256`，热生效）

## 常见问题

**端口 8080 被占用？** 设置环境变量 `INDEX_TRANSLATE_PORT=18080` 后启动服务，并相应把客户端 API URL 改为该端口。

**杀毒软件提示？** 安装包只是打包了 Python 官方嵌入版运行时与本项目脚本；服务只监听 127.0.0.1。

**上游不通？** 本地代理会把请求转发到 `https://index-translate.bilibili.com/v1`，需要能访问该地址的网络。
失败时查看 `%LOCALAPPDATA%\IndexTranslate\proxy.log`，或运行「自检服务状态」。

## 卸载

设置 → 应用 → Index-Translate 本地翻译服务 → 卸载（会自动停止后台服务并移除开机自启项）。
数据目录 `%LOCALAPPDATA%\IndexTranslate` 默认保留，可手动删除。

## 开源与署名

本项目为外围增强（开箱即用安装、便携运行时、接入器），核心翻译模型与接口来自
**IndexTeam / Index-Translate**（Apache License 2.0）。详见 `third_party/THIRD_PARTY_NOTICES.md`。
