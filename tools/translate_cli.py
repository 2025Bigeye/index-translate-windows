#!/usr/bin/env python3
"""translate_cli.py - 命令行翻译接入器 (Connector #1).

Usage:
    translate "Hello world"                 # auto -> Chinese
    translate -t en "你好，世界"
    type file.txt | translate -t en         # stdin
    translate --serve-check                 # is the local proxy up?

It talks to the local OpenAI-compatible endpoint at http://127.0.0.1:8080/v1
(the local Index-Translate proxy). If the proxy is not running, it optionally
starts it via itproxy.start() (--autostart, default on).

Pure standard library; works with the bundled portable Python.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itproxy  # noqa: E402

LANG_NAMES = {
    "zh": "中文", "en": "英语", "ja": "日语", "ko": "韩语", "fr": "法语",
    "de": "德语", "es": "西班牙语", "ru": "俄语", "pt": "葡萄牙语",
}


def build_prompt(text: str, target: str, source: str, instruction: str) -> str:
    tgt = LANG_NAMES.get(target, target)
    src = LANG_NAMES.get(source, source) if source and source != "auto" else ""
    head = f"请将以下{src + '文本' if src else '文本'}翻译为{tgt}，直接输出翻译结果，不要进行任何解释。"
    if instruction:
        head += f"\n约束要求：{instruction}"
    return head + "\n\n" + text


def translate(text: str, target: str = "zh", source: str = "auto",
              model: str = itproxy.MODEL, instruction: str = "",
              temperature: float = 0.0, timeout: int = 120) -> str:
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": build_prompt(text, target, source, instruction)}],
        "temperature": temperature,
        "stream": False,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        itproxy.base_url() + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer index"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        obj = json.loads(r.read().decode("utf-8"))
    return obj["choices"][0]["message"]["content"].strip()


def _interactive(args) -> int:
    """双击 translate.bat 时的交互式翻译，输入空行退出。"""
    print("Index-Translate 交互式翻译  目标语言=%s  （输入空行或 Ctrl+C 退出）" % args.target)
    if not itproxy.models_ok():
        print("本地翻译服务未运行，正在启动…")
        if itproxy.start() != 0:
            return 2
    while True:
        try:
            line = input("\n原文> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not line:
            return 0
        try:
            out = translate(line, args.target, args.source, args.model,
                            args.instruction, args.temperature, args.timeout)
            print("译文> " + out)
        except Exception as e:  # noqa: BLE001
            print("翻译失败: %s" % e, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Index-Translate 命令行翻译接入器")
    ap.add_argument("text", nargs="?", help="要翻译的文本；省略则从 stdin 读取")
    ap.add_argument("-t", "--target", default="zh", help="目标语言，默认 zh（中文）")
    ap.add_argument("-s", "--source", default="auto", help="源语言，默认 auto")
    ap.add_argument("-m", "--model", default=itproxy.MODEL)
    ap.add_argument("-i", "--instruction", default="", help="附加翻译约束/风格说明")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--no-autostart", action="store_true",
                    help="代理没跑时不要自动启动")
    ap.add_argument("--timeout", type=int, default=120)
    args = ap.parse_args(argv)

    text = args.text
    if not text:
        if not sys.stdin.isatty():
            text = sys.stdin.read().strip()
    if not text and args.text is None and not args.no_autostart:
        # 双击/无输入：进入交互模式，方便非命令行用户
        return _interactive(args)
    if not text:
        ap.error("没有输入文本：请提供命令行参数或通过 stdin 输入")

    if not itproxy.models_ok():
        if args.no_autostart:
            print("本地翻译代理未运行，请先运行 itproxy.py start 或安装器的启动快捷方式", file=sys.stderr)
            return 2
        if itproxy.start() != 0:
            return 2

    try:
        result = translate(text, args.target, args.source, args.model,
                           args.instruction, args.temperature, args.timeout)
    except urllib.error.HTTPError as e:
        print(f"翻译失败 HTTP {e.code}: {e.read()[:200]!r}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"翻译失败: {e}", file=sys.stderr)
        return 1
    sys.stdout.reconfigure(encoding="utf-8") if hasattr(sys.stdout, "reconfigure") else None
    print(result)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
