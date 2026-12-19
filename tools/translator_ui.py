#!/usr/bin/env python3
"""translator_ui.py - Index-Translate 本地翻译控制台（tkinter + 原生托盘）。

定位：本地翻译引擎的“服务控制台”，不是翻译器。主界面只有三件事：
  * 看服务状态、启停服务、做一次真实翻译自检；
  * 逐字段点击复制插件接入配置（API URL / 模型 / API Key）；
  * 折叠的连通性测试、常见问题与高级设置。

线程模型：所有 Tk / 剪贴板 / 窗口操作只在主线程执行；阻塞工作放后台线程，
结果经线程安全队列回主线程；状态探测同一时刻最多一个、旧结果按代际丢弃。

纯标准库；托盘用 ctypes 调 Shell_NotifyIcon，零新增依赖。
"""
from __future__ import annotations

import ctypes
import hashlib
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import itproxy  # noqa: E402
import translate_cli  # noqa: E402
from tray_win import TrayIcon  # noqa: E402

try:
    import tkinter as tk
    from tkinter import ttk, messagebox, scrolledtext
    HAS_TK = True
except Exception:  # pragma: no cover
    HAS_TK = False

ROOT = Path(__file__).resolve().parent.parent

# ---- palette -------------------------------------------------------------
BG = "#F3F6FA"
CARD = "#FFFFFF"
BORDER = "#E2E8F0"
FIELD_BG = "#EEF3F8"
TEXT = "#1F2937"
MUTED = "#64748B"
NAVY = "#1F4E79"
ACCENT = "#0F9B94"
GREEN = "#15803D"
RED = "#B91C1C"
WARN_BG = "#FFF4E5"
WARN_FG = "#92400E"
FLASH = "#DCFCE7"


def _icon_asset(name: str) -> Path | None:
    for p in (ROOT / "assets" / "icons" / f"{name}.ico",
              ROOT / "assets" / "icons" / "v2" / "ico" / f"{name}.ico"):
        if p.is_file():
            return p
    return None


def _instance_hash(directory: str | None = None) -> str:
    d = os.path.normcase(os.path.abspath(directory or itproxy.data_dir()))
    return hashlib.sha1(d.encode("utf-8", "replace")).hexdigest()[:16]


def _event_name(kind: str, directory: str | None = None) -> str:
    return f"Local\\IndexTranslate{kind}-{_instance_hash(directory)}"


def _mutex_name(directory: str | None = None) -> str:
    return "Local\\IndexTranslateGuiMutex-" + _instance_hash(directory)


def _channel_create(name: str):
    """Create an auto-reset named event; return handle or None."""
    if os.name != "nt":
        return None
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateEventW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int, ctypes.c_wchar_p]
        k.CreateEventW.restype = ctypes.c_void_p
        return k.CreateEventW(None, 0, 0, name) or None
    except Exception:
        return None


def _channel_signal(name: str) -> bool:
    if os.name != "nt":
        return False
    try:
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenEventW.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_wchar_p]
        k.OpenEventW.restype = ctypes.c_void_p
        k.SetEvent.argtypes = [ctypes.c_void_p]
        k.SetEvent.restype = ctypes.c_int
        k.CloseHandle.argtypes = [ctypes.c_void_p]
        k.CloseHandle.restype = ctypes.c_int
        h = k.OpenEventW(0x0002, 0, name)  # EVENT_MODIFY_STATE
        if not h:
            return False
        try:
            return bool(k.SetEvent(h))
        finally:
            k.CloseHandle(h)
    except Exception:
        return False


# ---- proxy-hijack heuristic (read-only, never modifies system settings) ----
def should_warn_proxy(proxy_enable, pac_url, override) -> bool:
    """True when a manual system proxy is enabled, has no PAC, and likely does
    not bypass loopback (so requests to 127.0.0.1 may be hijacked)."""
    if not proxy_enable:
        return False
    if (pac_url or "").strip():
        return False
    tokens = {t.strip().lower() for t in (override or "").split(";") if t.strip()}
    if "<-loopback>" in tokens:
        return True
    bypass = {"127.0.0.1", "127.*", "localhost", "127.0.0.0/8", "127.0.0.1/32", "*"}
    return not bool(tokens & bypass)


def read_wininet_proxy():
    try:
        import winreg
        key_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            def get(name, default):
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except FileNotFoundError:
                    return default
            return bool(get("ProxyEnable", 0)), str(get("AutoConfigURL", "") or ""), str(get("ProxyOverride", "") or "")
    except Exception:
        return False, "", ""


def _read_pid_file(name: str) -> int | None:
    try:
        with open(os.path.join(itproxy.data_dir(), name), encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def _write_pid_file(name: str, pid: int) -> None:
    try:
        with open(os.path.join(itproxy.data_dir(), name), "w", encoding="utf-8") as f:
            f.write(str(pid))
    except OSError:
        pass


def _remove_pid_file(name: str, pid: int) -> None:
    try:
        path = os.path.join(itproxy.data_dir(), name)
        if _read_pid_file(name) == pid:
            os.remove(path)
    except OSError:
        pass


def quit_running_console(timeout: float = 8.0) -> int:
    """Ask a running console of the same data dir to exit gracefully; force only if stuck."""
    data = itproxy.data_dir()
    _channel_signal(_event_name("Quit", data))
    pid = _read_pid_file("gui.pid")
    if pid and itproxy.pid_alive(pid):
        deadline = time.time() + timeout
        while time.time() < deadline and itproxy.pid_alive(pid):
            time.sleep(0.1)
        if itproxy.pid_alive(pid):
            try:
                import subprocess
                subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                               capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception:
                pass
    return 0


# ---- persistence of tray close preference ----------------------------------
def _load_bool_flag(directory) -> tuple[bool, str]:
    try:
        return True, str(directory.get("tray_confirm_close", 1)) == "1"
    except Exception:
        return False, True


# ============================================================================
class ConsoleApp:
    def __init__(self, root: tk.Tk, *, wake_handle=None, quit_handle=None, exit_handle=None):
        self.root = root
        self.q: queue.Queue = queue.Queue()
        self.wake_handle = wake_handle
        self.quit_handle = quit_handle
        self.exit_handle = exit_handle
        self.mutex_handle = None
        self.tray: TrayIcon | None = None
        self._tray_ok = False
        self._running = False
        self._known = False
        self._busy = False
        self._busy_kind: str | None = None
        self._translating = False
        self._exiting = False
        self._finished_exit = False
        self._shutting_down = False
        self._probe_inflight = False
        self._probe_epoch = 0
        self._models_open = False
        self._models_gen = 0
        self._selected_model = ""
        self._flash_tokens: dict[str, int] = {}
        self._tray_confirm = True
        self._pids: dict[str, int] = {}
        self._folds: dict[str, dict] = {}
        # Tk variables must exist before widgets bind to them.
        self.msg_var = tk.StringVar(self.root, "就绪")
        self.state_var = tk.StringVar(self.root, "检测中…")
        self._build_ui()
        self._bind_events()
        self._refresh_config_values()
        self._start_channels()
        self._start_tray()
        self._check_proxy_hint()
        self._update_controls()
        self._set_state_display()
        self.root.after(60, self._poll_queue)
        self.root.after(50, self._tick_probe)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        self.font_cn = ("Microsoft YaHei UI", 10)
        self.font_cn_b = ("Microsoft YaHei UI", 10, "bold")
        self.font_title = ("Microsoft YaHei UI", 16, "bold")
        self.font_mono = ("Consolas", 10)
        self.font_small = ("Microsoft YaHei UI", 9)
        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure("TFrame", background=CARD)
        style.configure("Primary.TButton", font=self.font_cn_b, padding=(14, 6),
                        background=ACCENT, foreground="#FFFFFF", borderwidth=0)
        style.map("Primary.TButton",
                  background=[("disabled", "#BFDAD6"), ("active", "#0B857F")],
                  foreground=[("disabled", "#F1FAF9")])
        style.configure("Secondary.TButton", font=self.font_cn, padding=(12, 6),
                        background="#FFFFFF", foreground=TEXT, bordercolor="#CBD5E1")
        style.map("Secondary.TButton", background=[("disabled", "#F1F5F9"), ("active", "#EEF3F8")],
                  foreground=[("disabled", "#94A3B8")])
        style.configure("TCombobox", padding=4)
        style.configure("TEntry", padding=5)

        self.root.title("Index-Translate 本地翻译控制台")
        self.root.geometry("800x640")
        self.root.minsize(720, 560)
        self.root.configure(bg=BG)
        icon = _icon_asset("gui")
        if icon is not None:
            try:
                self.root.iconbitmap(default=str(icon))
            except tk.TclError:
                pass

        # -------- bottom status bar (packed first so it stays pinned) --------
        bar = tk.Frame(self.root, bg="#E8EEF5")
        bar.pack(side="bottom", fill="x")
        tk.Label(bar, textvariable=self.msg_var, bg="#E8EEF5", fg="#334155",
                 font=self.font_small, anchor="w").pack(side="left", padx=16, pady=6)

        # -------- header --------
        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=18, pady=(14, 6))
        left = tk.Frame(header, bg=BG)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text="Index-Translate", bg=BG, fg=NAVY, font=self.font_title).pack(anchor="w")
        tk.Label(left, text="本地翻译引擎 · 为网页翻译插件提供 OpenAI 兼容接口",
                 bg=BG, fg=MUTED, font=self.font_small).pack(anchor="w", pady=(2, 0))
        right = tk.Frame(header, bg=BG)
        right.pack(side="right", anchor="e")
        self.state_lbl = tk.Label(right, textvariable=self.state_var, bg=BG, fg=MUTED,
                                  font=("Microsoft YaHei UI", 10, "bold"))
        self.state_lbl.pack(anchor="e")
        self.url_small_var = tk.StringVar(self.root, "")
        tk.Label(right, textvariable=self.url_small_var, bg=BG, fg=MUTED,
                 font=("Consolas", 9)).pack(anchor="e", pady=(2, 0))

        # -------- banner holder --------
        self.banner_holder = tk.Frame(self.root, bg=BG)
        self.banner_holder.pack(fill="x", padx=18)

        # -------- body --------
        self.body = tk.Frame(self.root, bg=BG)
        self.body.pack(fill="both", expand=True, padx=18, pady=(0, 6))

        # service actions card
        svc = tk.Frame(self.body, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        svc.pack(fill="x", pady=(0, 10))
        inner = tk.Frame(svc, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        self.start_btn = ttk.Button(inner, text="启动服务", style="Primary.TButton",
                                    command=lambda: self._do_service("start"))
        self.stop_btn = ttk.Button(inner, text="停止服务", style="Secondary.TButton",
                                   command=lambda: self._do_service("stop"))
        self.test_btn = ttk.Button(inner, text="自检翻译", style="Secondary.TButton",
                                   command=lambda: self._do_service("test"))
        self.start_btn.pack(side="left")
        self.stop_btn.pack(side="left", padx=(8, 0))
        self.test_btn.pack(side="left", padx=(8, 0))
        self.svc_hint_var = tk.StringVar(self.root, "翻译服务常驻后台；关闭窗口只会收进托盘。")
        tk.Label(inner, textvariable=self.svc_hint_var, bg=CARD, fg=MUTED,
                 font=self.font_small).pack(side="right")

        # -------- plugin config card --------
        cfg = tk.Frame(self.body, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        cfg.pack(fill="x", pady=(0, 10))
        tk.Label(cfg, text="插件接入配置", bg=CARD, fg=TEXT, font=self.font_cn_b).pack(anchor="w", padx=14, pady=(12, 0))
        tk.Label(cfg, text="点击字段即可复制（鼠标单击后复制）；协议必须是小写 http://，不要填 https://。",
                 bg=CARD, fg=MUTED, font=self.font_small).pack(anchor="w", padx=14, pady=(2, 8))
        fields = tk.Frame(cfg, bg=CARD)
        fields.pack(fill="x", padx=14, pady=(0, 6))
        self.url_var = tk.StringVar(self.root, "")
        self.key_var = tk.StringVar(self.root, "index")
        self.url_widget = self._make_copy_row(fields, "API URL", self.url_var, "API URL")
        self.key_widget = self._make_copy_row(fields, "API Key", self.key_var, "API Key")
        # model row: click to expand -> click a model -> copy it
        mrow = tk.Frame(fields, bg=CARD)
        mrow.pack(fill="x", pady=4)
        tk.Label(mrow, text="模型", width=14, anchor="w", bg=CARD, fg=MUTED,
                 font=self.font_cn).pack(side="left")
        self.model_prompt_var = tk.StringVar(self.root, "点击展开选择模型  ▸")
        self.model_widget = tk.Label(mrow, textvariable=self.model_prompt_var, anchor="w",
                                     bg=FIELD_BG, fg=TEXT, font=self.font_mono, padx=10, pady=6,
                                     cursor="hand2", takefocus=1, highlightthickness=1,
                                     highlightbackground="#D7E0EA")
        self.model_widget.pack(side="left", fill="x", expand=True)
        self.model_widget.bind("<Button-1>", lambda e: self._on_model_header())
        self.model_widget.bind("<Return>", lambda e: self._on_model_header())
        self.model_widget.bind("<space>", lambda e: self._on_model_header())
        self.model_panel = tk.Frame(cfg, bg="#F8FAFC")
        self.model_panel_msg_var = tk.StringVar(self.root, "")
        tk.Label(self.model_panel, textvariable=self.model_panel_msg_var, bg="#F8FAFC", fg=MUTED,
                 font=self.font_small, justify="left", anchor="w", wraplength=640).pack(
                     fill="x", padx=10, pady=(6, 2))
        self.model_buttons_frame = tk.Frame(self.model_panel, bg="#F8FAFC")
        self.model_buttons_frame.pack(fill="x", padx=10, pady=(0, 6))
        tk.Label(cfg, text="API Key 可填任意非空字符串（本地代理不校验）；模型由插件自动探测，或点击上方模型行实时读取并选择。",
                 bg=CARD, fg=MUTED, font=self.font_small).pack(anchor="w", padx=14, pady=(0, 12))

        # -------- foldable sections --------
        self._make_fold("test", "连通性测试（手动翻译一句话，验证服务与译文质量）")
        self._make_fold("faq", "常见问题与排查")
        self._make_fold("adv", "高级设置")
        self._build_test_content()
        self._build_faq_content()
        self._build_adv_content()
        self._fit_window()

    def _make_copy_row(self, parent, caption: str, var: tk.StringVar, key: str):
        row = tk.Frame(parent, bg=CARD)
        row.pack(fill="x", pady=4)
        tk.Label(row, text=caption, width=14, anchor="w", bg=CARD, fg=MUTED,
                 font=self.font_cn).pack(side="left")
        lbl = tk.Label(row, textvariable=var, anchor="w", bg=FIELD_BG, fg=TEXT,
                       font=self.font_mono, padx=10, pady=6, cursor="hand2",
                       takefocus=1, highlightthickness=1, highlightbackground="#D7E0EA")
        lbl.pack(side="left", fill="x", expand=True)
        lbl.bind("<Button-1>", lambda e, k=key: self._copy_field(k))
        lbl.bind("<Return>", lambda e, k=key: self._copy_field(k))
        lbl.bind("<space>", lambda e, k=key: self._copy_field(k))
        return lbl

    def _make_fold(self, key: str, title: str):
        wrapper = tk.Frame(self.body, bg=BG)
        wrapper.pack(fill="x", pady=(0, 6))
        btn = tk.Label(wrapper, text="▶  " + title, anchor="w", bg="#EAF1F8", fg=NAVY,
                       font=("Microsoft YaHei UI", 10, "bold"), padx=12, pady=7, cursor="hand2")
        btn.pack(fill="x")
        panel = tk.Frame(wrapper, bg=CARD, highlightbackground=BORDER, highlightthickness=1)
        self._folds[key] = {"title": title, "btn": btn, "panel": panel, "open": False,
                            "wrapper": wrapper}
        btn.bind("<Button-1>", lambda e, k=key: self._toggle_fold(k))

    def _toggle_fold(self, key: str):
        f = self._folds[key]
        f["open"] = not f["open"]
        if f["open"]:
            f["panel"].pack(fill="x")
            f["btn"].configure(text="▼  " + f["title"])
        else:
            f["panel"].pack_forget()
            f["btn"].configure(text="▶  " + f["title"])
        self._fit_window()

    def _build_test_content(self):
        panel = self._folds["test"]["panel"]
        inner = tk.Frame(panel, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        tk.Label(inner, text="原文（可输入你自己的内容，验证连通性与译文质量）", bg=CARD, fg=MUTED,
                 font=self.font_small).pack(anchor="w")
        self.src_text = tk.Text(inner, height=4, font=self.font_cn, wrap="word", relief="flat",
                                bg="#FFFFFF", highlightthickness=1, highlightbackground="#CFD9E3",
                                padx=8, pady=6)
        self.src_text.pack(fill="x", pady=(4, 8))
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x")
        tk.Label(row, text="目标语言", bg=CARD, fg=MUTED, font=self.font_cn).pack(side="left")
        self.tgt_var = tk.StringVar(self.root, "zh")
        ttk.Combobox(row, textvariable=self.tgt_var, width=7, state="readonly",
                     values=["zh", "en", "ja", "ko", "fr", "de", "es", "ru"]).pack(side="left", padx=(6, 12))
        tk.Label(row, text="约束（可选）", bg=CARD, fg=MUTED, font=self.font_cn).pack(side="left")
        self.inst_var = tk.StringVar(self.root, "")
        ttk.Entry(row, textvariable=self.inst_var, width=30).pack(side="left", padx=(6, 8), fill="x", expand=True)
        self.go_btn = ttk.Button(row, text="翻 译", style="Primary.TButton", command=self._translate)
        self.go_btn.pack(side="right")
        tk.Label(inner, text="译文", bg=CARD, fg=MUTED, font=self.font_small).pack(anchor="w", pady=(8, 0))
        self.dst_text = scrolledtext.ScrolledText(inner, height=4, font=self.font_cn, wrap="word",
                                                  relief="flat", bg="#FBFCFE",
                                                  highlightthickness=1, highlightbackground="#CFD9E3",
                                                  padx=8, pady=6)
        self.dst_text.pack(fill="x", pady=(4, 0))

    def _build_faq_content(self):
        panel = self._folds["faq"]["panel"]
        inner = tk.Frame(panel, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        faq = (
            "插件提示 Failed to fetch？\n"
            "① 地址必须是小写 http:// 而不是 https://：http://127.0.0.1:8080/v1（若你改过端口，用上方复制区的地址）。\n"
            "② 代理软件 / TUN 模式可能拦截本地回环：请把 127.0.0.1 与 localhost 加入直连或绕过列表。\n"
            "③ 确认上方状态是「运行中」，然后点「自检翻译」看接口是否真的能返回译文。\n"
            "\n"
            "怎么选模型？\n"
            "本控制台不预设模型；让插件自动探测，或点击「模型」行实时读取 /v1/models，再点一个模型复制。\n"
            "35B 质量好、适合长文整页；9B 更快、适合日常网页。\n"
            "\n"
            "改端口后插件连不上？\n"
            "在下方「高级设置」修改端口后，记得回到插件里重新点一下接口地址字段复制新地址。\n"
            "\n"
            "关闭窗口会怎样？\n"
            "窗口会收进系统托盘，服务继续在后台翻译；右键托盘图标选「退出（并停止服务）」才会真正结束。"
        )
        tk.Label(inner, text=faq, bg=CARD, fg=TEXT, font=self.font_small, justify="left",
                 anchor="w", wraplength=690).pack(fill="x")

    def _build_adv_content(self):
        panel = self._folds["adv"]["panel"]
        inner = tk.Frame(panel, bg=CARD)
        inner.pack(fill="x", padx=12, pady=10)
        row = tk.Frame(inner, bg=CARD)
        row.pack(fill="x")
        tk.Label(row, text="服务端口", bg=CARD, fg=TEXT, font=self.font_cn).pack(side="left")
        self.port_var = tk.StringVar(self.root, str(itproxy.port()))
        self.port_entry = ttk.Entry(row, textvariable=self.port_var, width=10)
        self.port_entry.pack(side="left", padx=(8, 8))
        self.port_apply_btn = ttk.Button(row, text="应用端口", style="Secondary.TButton",
                                         command=self._apply_port)
        self.port_apply_btn.pack(side="left")
        self.port_msg_var = tk.StringVar(self.root, "")
        tk.Label(inner, textvariable=self.port_msg_var, bg=CARD, fg=RED, font=self.font_small,
                 justify="left", anchor="w", wraplength=680).pack(fill="x", pady=(6, 0))
        self.port_note_var = tk.StringVar(self.root, 
            "修改端口后会自动重启本地服务，并同步更新上方复制区的 API URL；"
            "服务未运行时只保存设置，下次启动生效。")
        tk.Label(inner, textvariable=self.port_note_var, bg=CARD, fg=MUTED, font=self.font_small,
                 justify="left", anchor="w", wraplength=680).pack(fill="x", pady=(6, 0))
        self._sync_port_env_state()

    def _sync_port_env_state(self):
        env_active = itproxy.port_source() == "env"
        if env_active:
            self.port_entry.configure(state="disabled")
            self.port_apply_btn.configure(state="disabled")
            self.port_note_var.set("当前端口由环境变量 INDEX_TRANSLATE_PORT 指定（" + str(itproxy.port()) +
                                   "），不能在这里修改。")
        else:
            self.port_entry.configure(state="normal")
            self.port_apply_btn.configure(state="normal")
            self.port_note_var.set(
                "修改端口后会自动重启本地服务，并同步更新上方复制区的 API URL；"
                "服务未运行时只保存设置，下次启动生效。")

    def _bind_events(self):
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.bind("<Escape>", lambda e: self.root.withdraw())

    def _fit_window(self):
        try:
            self.root.update_idletasks()
            req_h = max(self.root.winfo_reqheight() + 8, 560)
            w = max(self.root.winfo_width(), 800)
            if abs(self.root.winfo_height() - req_h) > 4:
                self.root.geometry(f"{w}x{req_h}")
        except Exception:
            pass

    # ------------------------------------------------------------- channels
    def _start_channels(self):
        # watcher thread: wake (second launch) + quit (installer uninstall/upgrade)
        if os.name != "nt" or not (self.wake_handle and self.quit_handle and self.exit_handle):
            return
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.WaitForMultipleObjects.argtypes = [ctypes.c_uint32, ctypes.c_void_p, ctypes.c_int, ctypes.c_uint32]
        k.WaitForMultipleObjects.restype = ctypes.c_uint32

        def watch():
            handles = (ctypes.c_void_p * 3)(self.quit_handle, self.wake_handle, self.exit_handle)
            while True:
                r = k.WaitForMultipleObjects(3, handles, 0, 500)
                if r == 0:  # quit
                    self.q.put(("tray", "exit"))
                elif r == 1:  # wake
                    self.q.put(("tray", "open"))
                elif r == 2:  # exit watcher
                    return
                elif self._shutting_down:
                    return

        threading.Thread(target=watch, name="console-channel-watch", daemon=True).start()

    # ---------------------------------------------------------------- tray
    def _start_tray(self):
        running_icon = _icon_asset("tray-running")
        stopped_icon = _icon_asset("tray-stopped")
        start_icon = str(stopped_icon or _icon_asset("gui") or "")
        self.tray = TrayIcon(start_icon or None, tooltip="Index-Translate · 检测中…",
                             callback=lambda cmd: self.q.put(("tray", cmd)),
                             running=False, menu_enabled=False)
        try:
            self._tray_ok = bool(self.tray.start())
        except Exception:
            self._tray_ok = False
        self._tray_running_icon = str(running_icon or _icon_asset("gui") or "")
        self._tray_stopped_icon = str(stopped_icon or _icon_asset("gui") or "")

    def _tray_tooltip(self) -> str:
        if self._busy:
            return "Index-Translate · 正在操作…"
        if not self._known:
            return "Index-Translate · 检测中…"
        return "Index-Translate · 服务运行中" if self._running else "Index-Translate · 服务未运行"

    def _sync_tray(self):
        if not self._tray_ok or self.tray is None:
            return
        try:
            self.tray.set_state(
                running=self._running,
                tooltip=self._tray_tooltip(),
                icon_path=(self._tray_running_icon if self._running else self._tray_stopped_icon),
                menu_enabled=(not self._busy and not self._exiting),
            )
        except Exception:
            pass

    # ------------------------------------------------------- proxy warning
    def _check_proxy_hint(self):
        enable, pac, override = read_wininet_proxy()
        if not should_warn_proxy(enable, pac, override):
            return
        outer = tk.Frame(self.banner_holder, bg=WARN_BG, highlightbackground="#F0D8B0", highlightthickness=1)
        outer.pack(fill="x", pady=(0, 8))
        msg = ("系统代理可能拦截本地连接：若插件提示 Failed to fetch，请确认地址是 http://（不是 https://），"
               "并把 127.0.0.1、localhost 加入直连或绕过列表。")
        tk.Label(outer, text=msg, bg=WARN_BG, fg=WARN_FG, font=self.font_small,
                 justify="left", anchor="w", wraplength=680).pack(side="left", padx=10, pady=7, fill="x", expand=True)
        close = tk.Label(outer, text="×", bg=WARN_BG, fg=WARN_FG, font=("Microsoft YaHei UI", 11, "bold"),
                         cursor="hand2", padx=10)
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: outer.destroy())

    # ------------------------------------------------------------ controls
    def _refresh_config_values(self):
        self.url_var.set(itproxy.base_url())
        self.url_small_var.set(itproxy.base_url())

    def _update_controls(self):
        enabled = not self._busy and not self._exiting and self._known
        try:
            self.start_btn.configure(state=("normal" if (enabled and not self._running) else "disabled"))
            self.stop_btn.configure(state=("normal" if (enabled and self._running) else "disabled"))
            self.test_btn.configure(state=("normal" if (enabled and self._running) else "disabled"))
            self.go_btn.configure(state=("disabled" if (self._translating or self._exiting) else "normal"),
                                  text=("翻译中…" if self._translating else "翻 译"))
        except Exception:
            pass
        if self._busy or self._exiting or not self._known:
            self.port_apply_btn.configure(state="disabled")
            self.port_entry.configure(state="disabled")
        else:
            self._sync_port_env_state()

    def _set_state_display(self):
        if self._exiting:
            text, color = "◌ 正在退出…", MUTED
        elif self._busy_kind:
            m = {"start": "◌ 正在启动…", "stop": "◌ 正在停止…",
                 "test": "◌ 正在自检…", "port": "◌ 正在切换端口…"}
            text, color = m.get(self._busy_kind, "◌ 正在操作…"), ACCENT
        elif not self._known:
            text, color = "◌ 检测中…", MUTED
        elif self._running:
            text, color = "● 服务运行中", GREEN
        else:
            text, color = "○ 服务未运行", RED
        self.state_var.set(text)
        try:
            self.state_lbl.configure(fg=color)
        except Exception:
            pass

    # ------------------------------------------------------------- service
    def _do_service(self, kind: str):
        if self._busy or self._exiting:
            return
        if kind == "start" and self._running:
            return
        if kind in ("stop", "test") and not self._running:
            return
        self._busy = True
        self._busy_kind = kind
        self._probe_epoch += 1
        self._set_state_display()
        self._update_controls()
        self._sync_tray()
        label = {"start": "正在启动服务…", "stop": "正在停止服务…", "test": "正在自检翻译…"}[kind]
        self.msg_var.set(label)

        def worker():
            try:
                if kind == "start":
                    rc = itproxy.start()
                    msg = "服务已启动" if rc == 0 else "启动失败：端口可能被占用，或上游不可达；详见高级设置与 proxy.log"
                elif kind == "stop":
                    rc = itproxy.stop(timeout=3.0)
                    msg = "服务已停止" if rc == 0 else "停止失败：未能结束后台服务，详见 proxy.log"
                else:
                    rc = itproxy.test_translation("That's called PTSD, anon.")
                    msg = "自检通过：翻译接口正常，已能返回译文" if rc == 0 else "自检失败：服务未响应或上游网络异常，详见 proxy.log"
            except Exception as e:  # noqa: BLE001
                rc, msg = 1, "操作失败：" + str(e)
            self.q.put(("action_done", kind, rc, msg))

        threading.Thread(target=worker, name="service-action", daemon=True).start()

    # --------------------------------------------------------------- probe
    def _tick_probe(self):
        if self._shutting_down:
            return
        if not self._probe_inflight and not self._busy and not self._exiting:
            self._probe_inflight = True
            gen = self._probe_epoch

            def worker():
                try:
                    ok = itproxy.models_ok(1.5)
                except Exception:
                    ok = False
                self.q.put(("probe", gen, ok))

            threading.Thread(target=worker, name="status-probe", daemon=True).start()
        self.root.after(2500, self._tick_probe)

    # --------------------------------------------------------------- copy
    def _copy_value(self, key: str, value: str, widget=None):
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(value)
            self.root.update_idletasks()
        except tk.TclError:
            self.msg_var.set("复制失败：剪切板不可用")
            return False
        self.msg_var.set(f"已复制 {key}：{value}" if key != "API Key" else "已复制 API Key（任意非空即可）")
        if widget is not None:
            token = self._flash_tokens.get(key, 0) + 1
            self._flash_tokens[key] = token

            def restore(tok=token, w=widget, k=key):
                if self._flash_tokens.get(k) != tok:
                    return
                try:
                    w.configure(bg=FIELD_BG)
                except tk.TclError:
                    pass

            try:
                widget.configure(bg=FLASH)
                self.root.after(800, restore)
            except tk.TclError:
                pass
        return True

    def _copy_field(self, key: str):
        if key == "API URL":
            self._copy_value("API URL", self.url_var.get(), self.url_widget)
        elif key == "API Key":
            self._copy_value("API Key", self.key_var.get(), self.key_widget)
        elif key == "模型":
            if not self._selected_model:
                self._on_model_header()
                return
            self._copy_value("模型", self._selected_model, self.model_widget)

    # ------------------------------------------------------------- models
    def _on_model_header(self):
        if self._exiting:
            return
        if not self._models_open:
            self._models_open = True
            self.model_panel.pack(fill="x", padx=14, pady=(0, 8))
            self._fetch_models()
        else:
            # clicking the header while open retries loading
            self._fetch_models()
        self._fit_window()

    def _set_model_buttons(self, ids=None, message: str = ""):
        for child in self.model_buttons_frame.winfo_children():
            child.destroy()
        self.model_panel_msg_var.set(message)
        if ids:
            for mid in ids:
                b = tk.Button(self.model_buttons_frame, text=mid, anchor="w", relief="flat",
                              bg="#FFFFFF", fg=TEXT, font=self.font_mono, padx=10, pady=5,
                              cursor="hand2", bd=1, highlightthickness=0,
                              activebackground="#E6F4F1", activeforeground=NAVY,
                              command=lambda m=mid: self._choose_model(m))
                b.pack(fill="x", pady=2)
        self._fit_window()

    def _fetch_models(self):
        if not self._running:
            self._set_model_buttons(None, "本地翻译服务未运行：请先点击上方「启动服务」，启动后再点「模型」行读取。")
            return
        self._models_gen += 1
        gen = self._models_gen
        self._set_model_buttons(None, "正在从本地服务读取模型列表…")

        def worker():
            try:
                ids = itproxy.fetch_models(1.5)
                self.q.put(("models_done", gen, ids, None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("models_done", gen, [], str(e) or type(e).__name__))

        threading.Thread(target=worker, name="models-fetch", daemon=True).start()

    def _collapse_models_panel(self):
        self._models_open = False
        try:
            self.model_panel.pack_forget()
        except Exception:
            pass
        self._fit_window()

    def _choose_model(self, model_id: str):
        self._selected_model = model_id
        self.model_prompt_var.set(model_id + "  ▾")
        self._collapse_models_panel()
        self._copy_value("模型", model_id, self.model_widget)

    # ----------------------------------------------------------- port adv
    def _apply_port(self):
        if self._busy or self._exiting:
            return
        self.port_msg_var.set("")
        raw = self.port_var.get().strip()
        try:
            new_port = int(raw)
        except ValueError:
            self.port_msg_var.set("端口必须是 1024–65535 之间的整数")
            return
        if not (1024 <= new_port <= 65535):
            self.port_msg_var.set("端口必须是 1024–65535 之间的整数")
            return
        if itproxy.port_source() == "env":
            self.port_msg_var.set("当前端口由环境变量 INDEX_TRANSLATE_PORT 指定，不能在这里修改")
            return
        old_port = itproxy.port()
        if new_port == old_port:
            self.port_msg_var.set("端口未变化")
            return
        if not self._running:
            try:
                itproxy.save_settings({"port": str(new_port)})
            except OSError as e:
                self.port_msg_var.set(f"保存设置失败：{e}")
                return
            self.port_var.set(str(new_port))
            self._refresh_config_values()
            self.msg_var.set(f"端口已保存为 {new_port}（服务未运行，将在下次启动时生效）")
            return
        # running: check new port free first
        try:
            import socket
            with socket.create_connection(("127.0.0.1", new_port), timeout=0.35):
                self.port_msg_var.set(f"端口 {new_port} 已被占用，请换一个端口")
                return
        except OSError:
            pass
        self._busy = True
        self._busy_kind = "port"
        self._probe_epoch += 1
        self._set_state_display()
        self._update_controls()
        self._sync_tray()
        self.msg_var.set(f"正在将服务切换到端口 {new_port}…")

        def worker():
            ok, err = False, ""
            try:
                itproxy.save_settings({"port": str(new_port)})
                rc_stop = itproxy.stop(timeout=3.0)
                rc_start = itproxy.start() if rc_stop == 0 else 1
                if rc_start == 0 and itproxy.models_ok(2.0):
                    ok = True
                else:
                    err = "新端口启动失败"
            except Exception as e:  # noqa: BLE001
                err = str(e)
            if ok:
                self.q.put(("port_done", new_port, True, "", True))
                return
            recovered = False
            try:
                itproxy.save_settings({"port": str(old_port)})
                try:
                    itproxy.stop(timeout=2.0)
                except Exception:
                    pass
                recovered = (itproxy.start() == 0)
            except Exception:
                recovered = False
            self.q.put(("port_done", new_port, False, err or "切换失败", recovered))

        threading.Thread(target=worker, name="port-switch", daemon=True).start()

    # ---------------------------------------------------------- translation
    def _translate(self):
        if self._translating or self._exiting:
            return
        if not self._running:
            messagebox.showinfo("提示", "本地翻译服务未运行，请先点「启动服务」。")
            return
        text = self.src_text.get("1.0", "end").strip()
        if not text:
            messagebox.showinfo("提示", "请先在上方输入要翻译的内容")
            return
        self._translating = True
        self._update_controls()
        self.msg_var.set("正在翻译…")
        tgt, inst = self.tgt_var.get(), self.inst_var.get().strip()

        def worker():
            try:
                out = translate_cli.translate(text, tgt, "auto", itproxy.MODEL, inst)
                self.q.put(("translate_done", out, None))
            except Exception as e:  # noqa: BLE001
                self.q.put(("translate_done", None, str(e) or type(e).__name__))

        threading.Thread(target=worker, name="translate-test", daemon=True).start()

    # ------------------------------------------------------------- polling
    def _poll_queue(self):
        if self._shutting_down:
            return
        try:
            while True:
                item = self.q.get_nowait()
                self._handle(item)
                if self._shutting_down:
                    return
        except queue.Empty:
            pass
        if not self._shutting_down:
            try:
                self.root.after(50, self._poll_queue)
            except tk.TclError:
                pass

    def _handle(self, item):
        kind = item[0]
        if kind == "probe":
            _, gen, ok = item
            self._probe_inflight = False
            if gen != self._probe_epoch or self._busy or self._exiting:
                return
            self._known = True
            changed = ok != self._running
            self._running = ok
            if changed or not self._known:
                pass
            if not ok and self._models_open:
                self._set_model_buttons(None, "本地翻译服务已停止：请先点击上方「启动服务」。")
            self._update_controls()
            self._set_state_display()
            self._sync_tray()
        elif kind == "action_done":
            _, act, rc, msg = item
            self._busy = False
            self._busy_kind = None
            self._probe_epoch += 1
            if act == "start":
                self._running = (rc == 0)
            elif act == "stop":
                # stop(): rc==0 means it really stopped; otherwise keep running state.
                self._running = False if rc == 0 else True
            # A self-test does not change the service's running state; the next
            # probe (or the message) reports the definitive state.
            self._known = True
            self.msg_var.set(msg)
            self._update_controls()
            self._set_state_display()
            self._sync_tray()
            if act == "start" and rc == 0 and self._models_open:
                self._fetch_models()
            if not self._running and self._models_open:
                self._set_model_buttons(None, "本地翻译服务未运行：请先点击上方「启动服务」。")
        elif kind == "models_done":
            _, gen, ids, err = item
            if gen != self._models_gen or not self._models_open:
                return
            if err:
                self._set_model_buttons(None, "读取模型列表失败：" + str(err) + "。点击「模型」行可重试。")
            else:
                self._set_model_buttons(ids, "点击下面任一模型即可复制（由本地服务实时返回）：")
        elif kind == "port_done":
            _, new_port, ok, err, recovered = item
            self._busy = False
            self._busy_kind = None
            self._probe_epoch += 1
            if ok:
                self._running = True
                self._known = True
                self.port_var.set(str(new_port))
                self.port_msg_var.set("")
                self.msg_var.set(f"端口已改为 {new_port}，服务已重启并在新地址提供翻译")
            else:
                self._running = bool(recovered)
                self._known = True
                self.port_var.set(str(itproxy.port()))
                self.port_msg_var.set(f"切换端口失败：{err}。已恢复原端口服务。" if recovered else f"切换端口失败：{err}；恢复原端口也失败了。")
                self.msg_var.set(f"切换端口失败：{err}")
            self._refresh_config_values()
            self._update_controls()
            self._set_state_display()
            self._sync_tray()
            if self._models_open and self._running:
                self._fetch_models()
        elif kind == "translate_done":
            _, out, err = item
            self._translating = False
            self._update_controls()
            if err:
                self.msg_var.set("翻译失败")
                messagebox.showerror("翻译失败", err + "\n\n请确认本地服务在运行，且网络能访问上游翻译接口。")
                return
            self.dst_text.delete("1.0", "end")
            self.dst_text.insert("1.0", out)
            self.msg_var.set("翻译完成")
        elif kind == "tray":
            cmd = item[1]
            self._handle_tray(cmd)
        elif kind == "exit_done":
            _, rc = item
            self._finalize_exit(rc)

    # ---------------------------------------------------------------- tray
    def _handle_tray(self, cmd: str):
        if cmd == "open":
            if self._exiting:
                return
            try:
                self.root.deiconify()
                self.root.lift()
                self.root.focus_force()
                self.root.after(80, lambda: self.root.state("normal"))
            except tk.TclError:
                pass
        elif cmd == "copy-url":
            if self._exiting:
                return
            if self._copy_value("API URL", itproxy.base_url(), None) and self._tray_ok and self.tray:
                try:
                    self.tray.balloon("Index-Translate", "API URL 已复制到剪贴板：" + itproxy.base_url())
                    self._flash_field_widget(self.url_widget, "API URL")
                except Exception:
                    pass
        elif cmd == "toggle":
            if self._busy or self._exiting:
                return
            self._do_service("stop" if self._running else "start")
        elif cmd == "exit":
            self._quit_app()

    def _flash_field_widget(self, widget, key: str):
        token = self._flash_tokens.get(key, 0) + 1
        self._flash_tokens[key] = token

        def restore(tok=token, w=widget, k=key):
            if self._flash_tokens.get(k) != tok:
                return
            try:
                w.configure(bg=FIELD_BG)
            except tk.TclError:
                pass

        try:
            widget.configure(bg=FLASH)
            self.root.after(800, restore)
        except tk.TclError:
            pass

    # ----------------------------------------------------------- close/exit
    def _on_close(self):
        if self._exiting:
            return
        if not self._tray_ok:
            self._quit_app()
            return
        if self._tray_confirm:
            confirm, remember = self._ask_hide_dialog()
            if not confirm:
                return
            if remember:
                try:
                    itproxy.save_settings({"tray_confirm_close": "0"})
                    self._tray_confirm = False
                except OSError:
                    pass
        self._hide_to_tray()

    def _ask_hide_dialog(self) -> tuple[bool, bool]:
        result = {"ok": False, "remember": False}
        dlg = tk.Toplevel(self.root)
        dlg.title("Index-Translate")
        dlg.configure(bg=CARD)
        dlg.transient(self.root)
        dlg.resizable(False, False)
        try:
            dlg.attributes("-topmost", True)
        except Exception:
            pass
        body = tk.Frame(dlg, bg=CARD)
        body.pack(padx=18, pady=(14, 8))
        tk.Label(body, text="关闭窗口后收进托盘，翻译服务继续在后台运行。", bg=CARD, fg=TEXT,
                 font=self.font_cn, justify="left").pack(anchor="w")
        tk.Label(body, text="如需彻底退出并停止服务，请右键托盘图标选「退出（并停止服务）」。",
                 bg=CARD, fg=MUTED, font=self.font_small).pack(anchor="w", pady=(4, 0))
        var = tk.BooleanVar(value=False)
        tk.Checkbutton(body, text="下次不再询问", variable=var, bg=CARD, fg=TEXT,
                       activebackground=CARD, font=self.font_small).pack(anchor="w", pady=(10, 0))
        btns = tk.Frame(dlg, bg=CARD)
        btns.pack(fill="x", padx=18, pady=(4, 14))
        def accept():
            result["ok"] = True
            result["remember"] = bool(var.get())
            dlg.destroy()
        def cancel():
            dlg.destroy()
        ttk.Button(btns, text="收进托盘", style="Primary.TButton", command=accept).pack(side="right")
        ttk.Button(btns, text="取消", style="Secondary.TButton", command=cancel).pack(side="right", padx=(0, 8))
        dlg.bind("<Return>", lambda e: accept())
        dlg.bind("<Escape>", lambda e: cancel())
        dlg.protocol("WM_DELETE_WINDOW", cancel)
        self.root.update_idletasks()
        try:
            x = self.root.winfo_rootx() + max(40, (self.root.winfo_width() - 420) // 2)
            y = self.root.winfo_rooty() + max(60, (self.root.winfo_height() - 180) // 2)
            dlg.geometry(f"+{x}+{y}")
        except Exception:
            pass
        dlg.grab_set()
        dlg.wait_window()
        return result["ok"], result["remember"]

    def _hide_to_tray(self):
        self.root.withdraw()
        if self._tray_ok and self.tray:
            try:
                self.tray.balloon("Index-Translate", "已收进托盘，翻译服务继续运行。右键托盘图标可退出（并停止服务）。")
            except Exception:
                pass

    def _quit_app(self):
        if self._exiting:
            return
        self._exiting = True
        self._probe_epoch += 1
        self._set_state_display()
        self._update_controls()
        self._sync_tray()
        self.msg_var.set("正在退出并停止本地翻译服务…")
        try:
            self.root.update_idletasks()
        except Exception:
            pass
        # Hard fallback (we are inside Tk's event loop, so the process can never
        # linger in the UI if the worker hangs).
        self.root.after(6000, lambda: self._finalize_exit(0, forced=True))
        done = threading.Event()
        self._exit_done_event = done

        def worker():
            rc = 1
            try:
                rc = itproxy.stop(timeout=3.0)
            except Exception as e:  # noqa: BLE001
                try:
                    self._log("stop failed: " + str(e))
                except Exception:
                    pass
            self.q.put(("exit_done", rc))
            done.wait(4.0)

        threading.Thread(target=worker, name="graceful-exit", daemon=True).start()

    def _log(self, text: str):
        try:
            path = os.path.join(itproxy.data_dir(), "gui.log")
            with open(path, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        except OSError:
            pass

    def _finalize_exit(self, rc: int, forced: bool = False):
        if self._finished_exit:
            return
        self._finished_exit = True
        if rc != 0 and not forced:
            self._log("exit finished with stop failure rc=" + str(rc))
        try:
            if self.tray is not None:
                self.tray.stop()
        except Exception:
            pass
        try:
            if self.exit_handle and os.name == "nt":
                k = ctypes.WinDLL("kernel32", use_last_error=True)
                k.SetEvent.argtypes = [ctypes.c_void_p]
                k.SetEvent.restype = ctypes.c_int
                k.SetEvent(self.exit_handle)
        except Exception:
            pass
        _remove_pid_file("gui.pid", os.getpid())
        ev = getattr(self, "_exit_done_event", None)
        if ev is not None:
            ev.set()
        # Destroying root cancels pending `after` callbacks; stop the queue pump
        # only after the tray/pid cleanup above has completed.
        self._shutting_down = True
        try:
            self.root.destroy()
        except Exception:
            pass


def _create_mutex(name: str):
    if os.name != "nt":
        return None, False
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_wchar_p]
    k.CreateMutexW.restype = ctypes.c_void_p
    handle = k.CreateMutexW(None, 0, name)
    already = ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    return handle, already


def run_gui(argv=None) -> int:
    if os.name != "nt":
        print("Index-Translate 控制台的托盘仅支持 Windows。")
        return 1
    # Under pythonw.exe stdout/stderr are None: redirect to a log before any print().
    if sys.stdout is None or sys.stderr is None:
        try:
            log = open(os.path.join(itproxy.data_dir(), "gui.log"), "a", encoding="utf-8", buffering=1)
            if sys.stdout is None:
                sys.stdout = log
            if sys.stderr is None:
                sys.stderr = log
        except OSError:
            pass
    # single instance per data dir; second launch just wakes the existing window
    handle, already = _create_mutex(_mutex_name())
    if already:
        _channel_signal(_event_name("Wake"))
        return 0
    _write_pid_file("gui.pid", os.getpid())
    wake = _channel_create(_event_name("Wake"))
    quit_ev = _channel_create(_event_name("Quit"))
    exit_ev = _channel_create(_event_name("Exit"))
    root = tk.Tk()
    app = ConsoleApp(root, wake_handle=wake, quit_handle=quit_ev, exit_handle=exit_ev)
    app.mutex_handle = handle
    try:
        root.mainloop()
    except KeyboardInterrupt:
        pass
    finally:
        if not app._finished_exit:
            try:
                app._finalize_exit(0)
            except Exception:
                pass
    return 0


def run_console() -> int:
    print("tkinter 不可用（便携 Python 不含 Tk）。使用命令行模式：")
    print("  itproxy.py config      查看接入配置")
    print('  translate "文本"       命令行翻译')
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--quit" in argv:
        return quit_running_console()
    return run_gui(argv) if HAS_TK else run_console()


if __name__ == "__main__":
    sys.exit(main())
