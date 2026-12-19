#!/usr/bin/env python3
"""first_run.py - one-time post-install initialization & helpers.

Called by the installer [Run] section and by the Start Menu shortcuts.
Everything here is idempotent (safe to run repeatedly).

  first_run.py init      ensure data dir, start proxy, wait until healthy,
                         write immersive-translate.json, write welcome.txt
  first_run.py start     start the proxy (no failure popup if already running)
  first_run.py stop      stop the proxy
  first_run.py config    rewrite the Immersive Translate config file
  first_run.py check     exit 0 if the local endpoint answers /v1/models
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itproxy  # noqa: E402


def _write_welcome(started: bool) -> str:
    c = itproxy.config_dict()
    path = os.path.join(itproxy.data_dir(), "welcome.txt")
    lines = [
        "Index-Translate 本地翻译引擎已安装",
        "=" * 44,
        "",
        "服务状态: " + ("已启动且通过自检" if started else "未检测到，请打开「翻译控制台」点「启动服务」"),
        "接口地址: " + c["base_url"] + "（必须用小写 http://，不要用 https://）",
        "API Key : " + c["api_key"] + "（任意非空即可）",
        "模型    : 不预设；让插件自动探测，或在控制台点击「模型」行实时读取后选择复制",
        "",
        "推荐接入纯净翻译（Pure Translate，MIT）或沉浸式翻译（Immersive Translate）:",
        "  翻译服务 -> 自定义 (OpenAI 兼容)",
        "  API URL  -> " + c["base_url"],
        "  API Key  -> index",
        "",
        "翻译控制台（开始菜单「翻译控制台」，或安装完成时自动打开）:",
        "  * 单击 API URL / API Key 字段即可复制，字段会闪绿",
        "  * 单击「模型」行展开实时模型列表，再点一个模型即复制",
        "  * 顶部可启动/停止服务、自检翻译；折叠区有连通性测试、常见问题、高级设置（改端口）",
        "  * 关闭窗口会收进系统托盘；右键托盘图标选「退出（并停止服务）」才真正退出",
        "  * 若插件报 Failed to fetch：确认地址是 http:// 不是 https://；并把 127.0.0.1 加入代理直连/绕过",
        "",
        "命令行翻译（可选安装）: translate \"要翻译的文本\"（-t en 指定目标语言）",
        "写入接入配置  : 开始菜单「写入沉浸式翻译配置」生成 immersive-translate.json",
        "",
        "数据/日志目录: " + itproxy.data_dir(),
        "",
        "说明：本程序为纯 Python 标准库实现的本地代理，仅监听 127.0.0.1 回环地址，",
        "所有翻译请求发往 index-translate.bilibili.com。",
    ]
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
    except OSError:
        pass
    return path


def cmd_init() -> int:
    started = itproxy.models_ok()
    if not started:
        rc = itproxy.start()
        started = rc == 0 and itproxy.models_ok()
    try:
        # create immersive-translate.json once (do not clobber user edits)
        cfg_path = os.path.join(itproxy.data_dir(), "immersive-translate.json")
        if not os.path.exists(cfg_path):
            with open(cfg_path, "w", encoding="utf-8") as f:
                json.dump(itproxy.config_dict(), f, ensure_ascii=False, indent=2)
    except OSError:
        pass
    welcome = _write_welcome(started)
    # record result for the installer's final page / log
    try:
        with open(os.path.join(itproxy.data_dir(), "last_init.log"), "w", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + f" started={started}\n")
    except OSError:
        pass
    print(("[ok] " if started else "[warn] ") + f"service started={started}; welcome={welcome}")
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "init"
    if cmd == "init":
        return cmd_init()
    if cmd == "start":
        return itproxy.start()
    if cmd == "stop":
        return itproxy.stop()
    if cmd == "check":
        return 0 if itproxy.models_ok() else 1
    if cmd == "config":
        return itproxy.config_write(None)
    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
