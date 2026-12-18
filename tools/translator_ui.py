#!/usr/bin/env python3
"""translator_ui.py - 图形化接入器 (Connector #2).

A tiny tkinter GUI that:
  * shows whether the local proxy is running and starts/stops it,
  * lets you type text and translate it via 127.0.0.1:8080/v1,
  * shows the Immersive Translate connection settings and copies them,
  * writes immersive-translate.json with one click.

Pure standard library (tkinter ships with the portable Python distribution;
if the embeddable build lacks tcl/tk, the script falls back to console mode).
"""
from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itproxy  # noqa: E402
import translate_cli  # noqa: E402

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext
    HAS_TK = True
except Exception:  # pragma: no cover
    HAS_TK = False


def _clipboard(root: tk.Misc, text: str) -> None:
    root.clipboard_clear()
    root.clipboard_append(text)
    root.update()


def run_gui() -> int:
    root = tk.Tk()
    root.title("Index-Translate 本地翻译接入器")
    root.geometry("760x560")
    root.minsize(620, 440)
    root.configure(bg="#f5f6fa")
    # 透明底应用图标：窗口标题栏与任务栏使用；开发态和安装态都从项目根查找。
    icon_path = Path(__file__).resolve().parent.parent / "assets" / "icons" / "gui.ico"
    if sys.platform == "win32" and icon_path.is_file():
        try:
            root.iconbitmap(default=str(icon_path))
        except tk.TclError:
            pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    font_cn = ("Microsoft YaHei UI", 10)
    style.configure("TLabelframe.Label", font=("Microsoft YaHei UI", 10, "bold"))

    # --- service status bar ------------------------------------------------
    top = ttk.Frame(root, padding=(12, 10))
    top.pack(fill="x")
    status_var = tk.StringVar(value="检测中…")
    status_lbl = ttk.Label(top, textvariable=status_var, font=font_cn)
    status_lbl.pack(side="left")
    for label, cmd in (("启动服务", "start"), ("停止服务", "stop"), ("自检翻译", "test")):
        ttk.Button(top, text=label, width=9,
                   command=lambda c=cmd: _service_action(c)).pack(side="right", padx=(6, 0))

    # --- input -------------------------------------------------------------
    in_frame = ttk.Labelframe(root, text=" 输入文本 ", padding=(10, 6))
    in_frame.pack(fill="both", expand=True, padx=12, pady=(0, 6))
    src_text = tk.Text(in_frame, height=7, font=font_cn, wrap="word", relief="flat",
                       bg="white", highlightthickness=1, highlightbackground="#cfd3dc")
    src_text.pack(fill="both", expand=True)

    # --- language row ------------------------------------------------------
    ctrl = ttk.Frame(root, padding=(12, 0))
    ctrl.pack(fill="x")
    ttk.Label(ctrl, text="目标语言", font=font_cn).pack(side="left")
    tgt_var = tk.StringVar(value="zh")
    ttk.Combobox(ctrl, textvariable=tgt_var, width=8, state="readonly",
                 values=["zh", "en", "ja", "ko", "fr", "de", "es", "ru"]).pack(side="left", padx=(4, 12))
    ttk.Label(ctrl, text="约束(可选)", font=font_cn).pack(side="left")
    inst_var = tk.StringVar()
    ttk.Entry(ctrl, textvariable=inst_var, width=34).pack(side="left", padx=(4, 8), fill="x", expand=True)
    go_btn = ttk.Button(ctrl, text="翻 译", width=10, command=lambda: _translate())
    go_btn.pack(side="right")

    # --- output ------------------------------------------------------------
    out_frame = ttk.Labelframe(root, text=" 译文 ", padding=(10, 6))
    out_frame.pack(fill="both", expand=True, padx=12, pady=(6, 6))
    dst_text = scrolledtext.ScrolledText(out_frame, height=7, font=font_cn, wrap="word",
                                         relief="flat", bg="#fbfcff",
                                         highlightthickness=1, highlightbackground="#cfd3dc")
    dst_text.pack(fill="both", expand=True)

    # --- connection info ---------------------------------------------------
    conn = ttk.Labelframe(root, text=" 沉浸式翻译 / OpenAI 客户端接入配置 ", padding=(10, 6))
    conn.pack(fill="x", padx=12, pady=(0, 10))
    cfg = itproxy.config_dict()
    info = (f"API URL: {cfg['base_url']}    |    模型: {cfg['model']}    |    "
            f"API Key: {cfg['api_key']}（任意非空）")
    ttk.Label(conn, text=info, font=("Consolas", 9)).pack(side="left")
    ttk.Button(conn, text="复制配置", width=9,
               command=lambda: _clipboard(root, json.dumps(cfg["immersive_translate"], ensure_ascii=False))).pack(side="right", padx=(4, 0))
    ttk.Button(conn, text="写入配置文件", width=13,
               command=lambda: _write_cfg()).pack(side="right")

    # ------------------------------------------------------------------ actions
    def refresh_status():
        ok = itproxy.models_ok(1.5)
        status_var.set(("● 本地翻译服务运行中  " + itproxy.base_url()) if ok
                       else "○ 本地翻译服务未运行（点右侧“启动服务”）")
        status_lbl.configure(foreground="#15803d" if ok else "#b91c1c")
        root.after(2500, refresh_status)

    def _service_action(cmd: str):
        def work():
            if cmd == "start":
                rc = itproxy.start()
                msg = "服务已启动" if rc == 0 else "启动失败，请查看 proxy.log"
            elif cmd == "stop":
                rc = itproxy.stop()
                msg = "服务已停止"
            else:
                rc = itproxy.test_translation("That's called PTSD, anon.")
                msg = "自检通过" if rc == 0 else "自检失败，请检查网络或查看 proxy.log"
            root.after(0, lambda: (status_var.set(msg), refresh_status()))
        threading.Thread(target=work, daemon=True).start()

    def _translate():
        text = src_text.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("提示", "请先在输入框里写点要翻译的内容")
            return
        go_btn.configure(state="disabled", text="翻译中…")

        def worker():
            try:
                out = translate_cli.translate(text, tgt_var.get(), "auto", itproxy.MODEL,
                                              inst_var.get().strip())
                err = None
            except Exception as e:  # noqa: BLE001
                out, err = None, str(e)

            def done():
                go_btn.configure(state="normal", text="翻 译")
                if err:
                    messagebox.showerror("翻译失败", err + "\n\n请确认本地服务在运行，且能访问上游 API。")
                    return
                dst_text.delete("1.0", "end")
                dst_text.insert("1.0", out)
            root.after(0, done)
        threading.Thread(target=worker, daemon=True).start()

    def _write_cfg():
        path = itproxy.config_write(None)
        messagebox.showinfo("已写入", f"已写入配置文件：\n{os.path.join(itproxy.data_dir(), 'immersive-translate.json')}")

    refresh_status()
    root.mainloop()
    return 0


def run_console() -> int:
    print("tkinter 不可用（便携 Python 不含 Tk）。使用命令行模式：")
    print("  itproxy.py config      查看接入配置")
    print("  translate \"文本\"       命令行翻译")
    return 0


if __name__ == "__main__":
    sys.exit(run_gui() if HAS_TK else run_console())
