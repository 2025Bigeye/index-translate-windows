#!/usr/bin/env python3
"""tray_win.py - minimal native Windows tray icon via ctypes (no third-party deps).

Runs a hidden message-only window on a dedicated thread; user gestures are
delivered to a callback as plain command strings:
    "open" | "copy-url" | "toggle" | "exit"
Left click / double click => "open". Right click shows a popup menu built with
TrackPopupMenu. All Win32 prototypes are declared explicitly (64-bit safe).
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import threading

WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1
WM_REFRESH = WM_APP + 2
WM_COMMAND = 0x0111
WM_DESTROY = 0x0002
WM_CLOSE = 0x0010
WM_LBUTTONUP = 0x0202
WM_LBUTTONDBLCLK = 0x0203
WM_RBUTTONUP = 0x0205
WM_CONTEXTMENU = 0x007B

NIF_MESSAGE = 0x01
NIF_ICON = 0x02
NIF_TIP = 0x04
NIF_INFO = 0x10
NIM_ADD = 0x00
NIM_MODIFY = 0x01
NIM_DELETE = 0x02
NIM_SETVERSION = 0x04
NOTIFYICON_VERSION_4 = 4
IMAGE_ICON = 1
LR_LOADFROMFILE = 0x0010
LR_DEFAULTSIZE = 0x0040
MF_STRING = 0x00
MF_SEPARATOR = 0x0800
MF_GRAYED = 0x01
TPM_RIGHTBUTTON = 0x0002
TPM_RETURNCMD = 0x0100
TPM_NONOTIFY = 0x0080


class NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint32),
        ("hWnd", ctypes.c_void_p),
        ("uID", ctypes.c_uint32),
        ("uFlags", ctypes.c_uint32),
        ("uCallbackMessage", ctypes.c_uint32),
        ("hIcon", ctypes.c_void_p),
        ("szTip", ctypes.c_wchar * 128),
        ("dwState", ctypes.c_uint32),
        ("dwStateMask", ctypes.c_uint32),
        ("szInfo", ctypes.c_wchar * 256),
        ("uVersion", ctypes.c_uint32),
        ("szInfoTitle", ctypes.c_wchar * 64),
        ("dwInfoFlags", ctypes.c_uint32),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", ctypes.c_void_p),
    ]


WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint64, ctypes.c_ssize_t)


class WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", ctypes.c_uint32),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", ctypes.c_void_p),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", ctypes.c_wchar_p),
        ("lpszClassName", ctypes.c_wchar_p),
        ("hIconSm", ctypes.c_void_p),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_P = ctypes.c_void_p
_U32 = ctypes.c_uint32
_I = ctypes.c_int
_Q = ctypes.c_uint64
_SS = ctypes.c_ssize_t
_W = ctypes.c_wchar_p

_user32.RegisterClassW.restype = ctypes.c_uint16
_user32.RegisterClassW.argtypes = [_P]
_user32.CreateWindowExW.restype = _P
_user32.CreateWindowExW.argtypes = [_U32, _W, _W, _U32, _I, _I, _I, _I, _P, _P, _P, _P]
_user32.DestroyWindow.restype = _I
_user32.DestroyWindow.argtypes = [_P]
_user32.PostMessageW.restype = _I
_user32.PostMessageW.argtypes = [_P, _U32, _Q, _SS]
_user32.PostQuitMessage.restype = None
_user32.PostQuitMessage.argtypes = [_I]
_user32.GetMessageW.restype = _I
_user32.GetMessageW.argtypes = [_P, _P, _U32, _U32]
_user32.TranslateMessage.restype = _I
_user32.TranslateMessage.argtypes = [_P]
_user32.DispatchMessageW.restype = _SS
_user32.DispatchMessageW.argtypes = [_P]
_user32.DefWindowProcW.restype = _SS
_user32.DefWindowProcW.argtypes = [_P, _U32, _Q, _SS]
_user32.LoadImageW.restype = _P
_user32.LoadImageW.argtypes = [_P, _W, _U32, _I, _I, _U32]
_user32.LoadIconW.restype = _P
_user32.LoadIconW.argtypes = [_P, _P]
_user32.DestroyIcon.restype = _I
_user32.DestroyIcon.argtypes = [_P]
_user32.CreatePopupMenu.restype = _P
_user32.CreatePopupMenu.argtypes = []
_user32.AppendMenuW.restype = _I
_user32.AppendMenuW.argtypes = [_P, _U32, _Q, _W]
_user32.GetCursorPos.restype = _I
_user32.GetCursorPos.argtypes = [_P]
_user32.SetForegroundWindow.restype = _I
_user32.SetForegroundWindow.argtypes = [_P]
_user32.TrackPopupMenu.restype = _I
_user32.TrackPopupMenu.argtypes = [_P, _U32, _I, _I, _I, _P, _P]
_user32.DestroyMenu.restype = _I
_user32.DestroyMenu.argtypes = [_P]
_user32.RegisterWindowMessageW.restype = _U32
_user32.RegisterWindowMessageW.argtypes = [_W]
_user32.UnregisterClassW.restype = _I
_user32.UnregisterClassW.argtypes = [_W, _P]

_kernel32.GetModuleHandleW.restype = _P
_kernel32.GetModuleHandleW.argtypes = [_W]

_shell32.Shell_NotifyIconW.restype = _I
_shell32.Shell_NotifyIconW.argtypes = [_U32, _P]


class TrayIcon:
    """One tray icon with a native right-click menu. Call start() once from the
    Tk thread; all public methods are safe to call from that thread afterwards."""

    _uid_counter = 10

    def __init__(self, icon_path: str | None, tooltip: str = "Index-Translate",
                 callback=None, running: bool = False, menu_enabled: bool = True):
        self.icon_path = icon_path
        self.tooltip = tooltip
        self.callback = callback or (lambda _cmd: None)
        self.running = running
        self.menu_enabled = menu_enabled
        self._hwnd = None
        self._hicon = None
        self._thread = None
        self._tray_added = False
        self._quit = False
        self._wm_taskbar_created = 0
        self._wndproc_ref = None
        self._class_name = None
        TrayIcon._uid_counter += 1
        self.uid = TrayIcon._uid_counter

    # ------------------------------------------------------------ lifecycle
    def start(self) -> bool:
        if self._thread is not None:
            return bool(self._tray_added)
        self._quit = False
        ready = threading.Event()

        def run():
            self._loop(ready)

        self._thread = threading.Thread(target=run, name="tray-message-loop", daemon=True)
        self._thread.start()
        ready.wait(3.0)
        return bool(self._tray_added)

    def stop(self) -> None:
        """Remove the icon and end the message loop (idempotent, non-blocking-ish)."""
        self._quit = True
        try:
            if self._hwnd:
                _user32.PostMessageW(self._hwnd, WM_CLOSE, 0, 0)
        except Exception:
            pass
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=1.5)
        self._thread = None
        self._hwnd = None
        self._tray_added = False

    def _post_cmd(self, cmd: str) -> None:
        try:
            self.callback(cmd)
        except Exception:
            pass

    # -------------------------------------------------------------- public
    def set_state(self, running: bool | None = None, tooltip: str | None = None,
                  icon_path: str | None = None, menu_enabled: bool | None = None) -> None:
        if running is not None:
            self.running = running
        if tooltip is not None:
            self.tooltip = tooltip
        if icon_path is not None:
            self.icon_path = icon_path
        if menu_enabled is not None:
            self.menu_enabled = menu_enabled
        if self._hwnd:
            try:
                _user32.PostMessageW(self._hwnd, WM_REFRESH, 0, 0)
            except Exception:
                pass

    def balloon(self, title: str, text: str) -> None:
        """Show a non-modal tray balloon notification."""
        if not self._hwnd or not self._tray_added:
            return
        try:
            nid = self._make_nid()
            nid.uFlags = NIF_INFO | NIF_TIP | NIF_ICON
            nid.szInfo = text[:255]
            nid.szInfoTitle = title[:63]
            nid.dwInfoFlags = 0x01  # NIIF_INFO
            nid.hIcon = self._hicon
            nid.szTip = (self.tooltip or "Index-Translate")[:127]
            _shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))
        except Exception:
            pass

    # ---------------------------------------------------------- internals
    def _make_nid(self) -> NOTIFYICONDATAW:
        nid = NOTIFYICONDATAW()
        nid.cbSize = ctypes.sizeof(NOTIFYICONDATAW)
        nid.hWnd = self._hwnd
        nid.uID = self.uid
        return nid

    def _load_icon(self, path: str | None):
        if not path or not os.path.isfile(path):
            return None
        h = _user32.LoadImageW(None, path, IMAGE_ICON, 0, 0, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        return h or None

    def _ensure_tray(self) -> bool:
        nid = self._make_nid()
        nid.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        nid.uCallbackMessage = WM_TRAYICON
        nid.szTip = (self.tooltip or "Index-Translate")[:127]
        if self._hicon:
            try:
                _user32.DestroyIcon(self._hicon)
            except Exception:
                pass
        self._hicon = self._load_icon(self.icon_path) or _user32.LoadIconW(None, ctypes.c_void_p(32512))
        nid.hIcon = self._hicon
        ok = _shell32.Shell_NotifyIconW(NIM_ADD, ctypes.byref(nid))
        if ok:
            nid.uVersion = NOTIFYICON_VERSION_4
            _shell32.Shell_NotifyIconW(NIM_SETVERSION, ctypes.byref(nid))
        self._tray_added = bool(ok)
        return self._tray_added

    def _update_tray(self) -> None:
        if not self._tray_added:
            return
        nid = self._make_nid()
        nid.uFlags = NIF_TIP | NIF_ICON
        new_icon = self._load_icon(self.icon_path)
        if new_icon and new_icon != self._hicon:
            try:
                _user32.DestroyIcon(self._hicon)
            except Exception:
                pass
            self._hicon = new_icon
        nid.hIcon = self._hicon
        nid.szTip = (self.tooltip or "Index-Translate")[:127]
        _shell32.Shell_NotifyIconW(NIM_MODIFY, ctypes.byref(nid))

    def _remove_tray(self) -> None:
        try:
            nid = self._make_nid()
            nid.uFlags = 0
            _shell32.Shell_NotifyIconW(NIM_DELETE, ctypes.byref(nid))
        except Exception:
            pass
        self._tray_added = False

    def _show_menu(self) -> None:
        hmenu = _user32.CreatePopupMenu()
        flags = MF_STRING | (0 if self.menu_enabled else MF_GRAYED)
        _user32.AppendMenuW(hmenu, flags, 1, "打开控制台")
        _user32.AppendMenuW(hmenu, flags, 2, "复制 API URL")
        _user32.AppendMenuW(hmenu, MF_SEPARATOR, 0, None)
        _user32.AppendMenuW(hmenu, flags, 3, "停止服务" if self.running else "启动服务")
        _user32.AppendMenuW(hmenu, flags, 4, "退出（并停止服务）")
        pt = wintypes.POINT()
        _user32.GetCursorPos(ctypes.byref(pt))
        _user32.SetForegroundWindow(self._hwnd)
        cmd = _user32.TrackPopupMenu(hmenu, TPM_RIGHTBUTTON | TPM_RETURNCMD | TPM_NONOTIFY,
                                      pt.x, pt.y, 0, self._hwnd, None)
        _user32.PostMessageW(self._hwnd, 0, 0, 0)  # WM_NULL
        _user32.DestroyMenu(hmenu)
        if cmd == 1:
            self._post_cmd("open")
        elif cmd == 2:
            self._post_cmd("copy-url")
        elif cmd == 3:
            self._post_cmd("toggle")
        elif cmd == 4:
            self._post_cmd("exit")

    def _loop(self, ready: threading.Event) -> None:
        hinst = _kernel32.GetModuleHandleW(None)
        self._wndproc_ref = WNDPROC(self._wndproc)
        cls_name = f"IndexTranslateTray{self.uid}_{os.getpid()}"
        self._class_name = cls_name
        wc = WNDCLASSW()
        wc.style = 0
        wc.lpfnWndProc = self._wndproc_ref
        wc.cbClsExtra = 0
        wc.cbWndExtra = 0
        wc.hInstance = hinst
        wc.hIcon = None
        wc.hCursor = None
        wc.hbrBackground = None
        wc.lpszMenuName = None
        wc.lpszClassName = cls_name
        wc.hIconSm = None
        if not _user32.RegisterClassW(ctypes.byref(wc)):
            ready.set()
            return
        hwnd = _user32.CreateWindowExW(0, cls_name, "Index-Translate Tray", 0,
                                       0, 0, 0, 0, None, None, hinst, None)
        if not hwnd:
            ready.set()
            return
        self._hwnd = hwnd
        self._wm_taskbar_created = _user32.RegisterWindowMessageW("TaskbarCreated")
        self._ensure_tray()
        ready.set()
        msg = wintypes.MSG()
        try:
            while True:
                r = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if r <= 0:
                    break
                _user32.TranslateMessage(ctypes.byref(msg))
                _user32.DispatchMessageW(ctypes.byref(msg))
                if self._quit:
                    break
        except Exception:
            pass
        finally:
            self._remove_tray()
            if self._hicon:
                try:
                    _user32.DestroyIcon(self._hicon)
                except Exception:
                    pass
                self._hicon = None
            if self._hwnd:
                _user32.DestroyWindow(self._hwnd)
                self._hwnd = None
            _user32.UnregisterClassW(cls_name, hinst)
            self._class_name = None

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAYICON:
                event = (lparam & 0xFFFF) if lparam else 0
                if event in (WM_LBUTTONUP, WM_LBUTTONDBLCLK):
                    self._post_cmd("open")
                elif event in (WM_RBUTTONUP, WM_CONTEXTMENU):
                    self._show_menu()
                return 0
            if msg == WM_REFRESH:
                self._update_tray()
                return 0
            if (self._wm_taskbar_created and msg == self._wm_taskbar_created) or msg == 0x8000 + 0x127:
                self._ensure_tray()
                return 0
            if msg == WM_CLOSE:
                if self._hwnd:
                    _user32.DestroyWindow(self._hwnd)
                return 0
            if msg == WM_DESTROY:
                self._remove_tray()
                _user32.PostQuitMessage(0)
                return 0
        except Exception:
            pass
        return _user32.DefWindowProcW(hwnd, msg, wparam, lparam)
