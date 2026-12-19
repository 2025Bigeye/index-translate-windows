#!/usr/bin/env python3
"""itproxy.py - local controller + connectors for the Index-Translate proxy.

Pure standard library, bundled portable-Python friendly.

Subcommands
-----------
  status                Show service/port/pid status
  start                 Start the proxy in the background (detached pythonw)
  stop                  Stop a running background proxy
  restart               stop + start
  serve                 Run the proxy in the foreground (used by launcher)
  test                  Send a real translation request through 127.0.0.1
  config                Print the client setup for Immersive Translate
  config-write [DIR]    Write immersive-translate.json to DIR (or default data dir)

The CLI translator lives in translate_cli.py, the GUI in translator_ui.py.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import settings_store  # noqa: E402

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS_DIR)
APP_DIR = os.path.join(ROOT, "app")
RUNTIME_PY = os.path.join(ROOT, "runtime", "python")
PROXY_SCRIPT = os.path.join(APP_DIR, "proxy_nogui.py")
CALL_API = os.path.join(APP_DIR, "inference", "llm", "call_api.py")

MODEL = "Index-Translate-35B-A3B"
HOST = "127.0.0.1"
STOP_EVENT_PREFIX = "Local\\IndexTranslateStop-"


def data_dir() -> str:
    env = os.environ.get("INDEX_TRANSLATE_DATA_DIR", "").strip()
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "IndexTranslate")
    os.makedirs(base, exist_ok=True)
    return base


def setting_file() -> str:
    return os.path.join(data_dir(), "setting.txt")


def base_setting_file() -> str:
    return os.path.join(APP_DIR, "setting.txt")


def load_settings() -> dict:
    """Merged settings: user data-dir setting.txt overrides the app's base setting.txt."""
    return settings_store.load([setting_file(), base_setting_file()])


def save_settings(updates: dict) -> None:
    """Persist only the given keys into the user's setting.txt (atomic, keeps others)."""
    settings_store.save(setting_file(), updates)


def port_source() -> str:
    """Where the effective port comes from: 'env', 'settings' or 'default'."""
    env = os.environ.get("INDEX_TRANSLATE_PORT", "").strip()
    if env and settings_store.valid_port(env) is not None:
        return "env"
    return "settings" if "port" in load_settings().get("raw", {}) else "default"


def port() -> int:
    return settings_store.effective_port([setting_file(), base_setting_file()])


def stop_event_name(directory: "str | None" = None) -> str:
    """Well-known Win32 event name for the proxy serving one data directory."""
    import hashlib
    d = os.path.normcase(os.path.abspath(directory or data_dir()))
    return STOP_EVENT_PREFIX + hashlib.sha1(d.encode("utf-8", "replace")).hexdigest()[:16]


def pid_file() -> str:
    return os.path.join(data_dir(), "proxy.pid")


def log_file() -> str:
    return os.path.join(data_dir(), "proxy.log")


def base_url() -> str:
    return f"http://{HOST}:{port()}/v1"


def runtime_python(windowless: bool = True) -> str:
    """Resolve the interpreter: bundled portable python first, then system."""
    for exe in ((("pythonw.exe", "python.exe") if windowless else ("python.exe", "pythonw.exe"))):
        cand = os.path.join(RUNTIME_PY, exe)
        if os.path.isfile(cand):
            return cand
    for name in ("pythonw.exe" if windowless else "python.exe", "python.exe", "pythonw.exe"):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError("No Python runtime found (runtime/python or PATH).")


def _child_env() -> dict:
    env = os.environ.copy()
    env["INDEX_TRANSLATE_DATA_DIR"] = data_dir()
    env["INDEX_TRANSLATE_PORT"] = str(port())
    env["PYTHONIOENCODING"] = "utf-8"
    # keep user-site out of the bundled embeddable runtime
    env.setdefault("PYTHONNOUSERSITE", "1")
    return env


def read_pid() -> int | None:
    try:
        with open(pid_file(), encoding="utf-8") as f:
            return int(f.read().strip())
    except (OSError, ValueError):
        return None


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
            capture_output=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.decode("mbcs", "replace") if os.name == "nt" else ""
        return f'"{pid}"' in out or f",{pid}," in out
    except Exception:
        return False


def http_ready(timeout: float = 1.5) -> bool:
    """True when something answers on the local port (any HTTP response)."""
    try:
        with socket.create_connection((HOST, port()), timeout=timeout):
            return True
    except OSError:
        return False


def port_listener_pid(target_port: "int | None" = None) -> int | None:
    """PID listening on 127.0.0.1:<port> if it is our proxy_nogui, else None.

    Used only as a safe fallback when proxy.pid is missing/stale (legacy
    installs): the listener must be on OUR configured port and its command
    line must reference proxy_nogui.py, so another data dir's instance can
    never be hit by mistake.
    """
    p = target_port or port()
    try:
        out = subprocess.run(
            ["netstat", "-ano", "-p", "TCP"],
            capture_output=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout.decode("mbcs", "replace") if os.name == "nt" else ""
    except Exception:
        return None
    for line in out.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        local, state, own = parts[1], parts[3].upper(), parts[4]
        if state != "LISTENING" or not local.endswith(f":{p}") or not own.isdigit():
            continue
        pid = int(own)
        try:
            cmd = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 f"(Get-CimInstance Win32_Process -Filter \"ProcessId={pid}\").CommandLine"],
                capture_output=True, timeout=15,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout.decode("mbcs", "replace").lower()
        except Exception:
            return None
        if "proxy_nogui.py" in cmd:
            return pid
    return None


def models_ok(timeout: float = 3.0) -> bool:
    try:
        req = urllib.request.Request(f"{base_url()}/models")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200 and b"Index-Translate" in r.read()
    except Exception:
        return False


def fetch_models(timeout: float = 1.5) -> list[str]:
    """Live model ids from the local proxy's /v1/models. Raises on failure."""
    req = urllib.request.Request(f"{base_url()}/models")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if r.status != 200:
            raise RuntimeError(f"HTTP {r.status}")
        obj = json.loads(r.read().decode("utf-8"))
    data = obj.get("data")
    if not isinstance(data, list):
        raise RuntimeError("upstream returned no model list")
    ids = []
    for item in data:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and item["id"].strip():
            ids.append(item["id"].strip())
    if not ids:
        raise RuntimeError("模型列表为空")
    return ids


def _set_stop_event(directory: str) -> bool:
    """Signal the proxy's graceful-stop event (Windows). False if not available."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.OpenEventW.restype = wintypes.HANDLE
        kernel32.SetEvent.argtypes = [wintypes.HANDLE]
        kernel32.SetEvent.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL
        handle = kernel32.OpenEventW(0x0002, False, stop_event_name(directory))  # EVENT_MODIFY_STATE
        if not handle:
            return False
        try:
            return bool(kernel32.SetEvent(handle))
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def start() -> int:
    if models_ok():
        print(f"[ok] already running: {base_url()}")
        return 0
    pid = read_pid()
    if pid_alive(pid):
        # process alive but not yet listening: wait briefly
        for _ in range(20):
            if models_ok(0.5):
                print(f"[ok] running: {base_url()}")
                return 0
            time.sleep(0.25)
    if http_ready(0.4):
        print(f"[fail] port {port()} is already in use by another program; "
              f"set port=<number> in setting.txt or INDEX_TRANSLATE_PORT", file=sys.stderr)
        return 1
    exe = runtime_python(windowless=True)
    log = log_file()
    with open(log, "ab") as lf:
        proc = subprocess.Popen(
            [exe, PROXY_SCRIPT],
            cwd=ROOT, env=_child_env(),
            stdin=subprocess.DEVNULL, stdout=lf, stderr=lf,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    deadline = time.time() + 25
    while time.time() < deadline:
        rc = proc.poll()
        if rc is not None and rc != 0:
            print(f"[fail] proxy exited early rc={rc}; see {log}", file=sys.stderr)
            return 1
        if models_ok(1.0):
            try:
                with open(pid_file(), "w", encoding="utf-8") as f:
                    f.write(str(proc.pid))
            except OSError:
                pass
            print(f"[ok] started pid={proc.pid}: {base_url()}")
            return 0
        time.sleep(0.4)
    print(f"[fail] proxy not ready after 25s; see {log}", file=sys.stderr)
    return 1


def stop(timeout: float = 3.0) -> int:
    """Gracefully stop the proxy (signal, bounded wait, force only if still alive).

    Returns 0 only when the process is gone and its port released.
    """
    pid = read_pid()
    if not pid_alive(pid):
        # Safe fallback only: the process listening on OUR configured port must
        # be running proxy_nogui.py. Never scan/kill arbitrary proxy processes
        # from other data directories or ports.
        pid = port_listener_pid()
    if not pid_alive(pid):
        print("[info] not running")
        return 0
    # 1) ask nicely through the named stop event (the proxy's main thread is
    #    serving call_api.serve_forever(); a daemon thread calls shutdown()).
    _set_stop_event(data_dir())
    deadline = time.time() + max(0.1, timeout)
    while time.time() < deadline:
        if not pid_alive(pid):
            break
        time.sleep(0.1)
    # 2) only if it is STILL alive after the grace period, force it.
    forced = False
    if pid_alive(pid):
        forced = True
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                           capture_output=True, timeout=15,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as e:
            print(f"[fail] could not stop pid={pid}: {e}", file=sys.stderr)
            return 1
        end = time.time() + 3.0
        while time.time() < end and pid_alive(pid):
            time.sleep(0.1)
    # 3) wait for the port to be released, then clear the pid file.
    end = time.time() + 3.0
    while time.time() < end and http_ready(0.2):
        time.sleep(0.1)
    try:
        os.remove(pid_file())
    except OSError:
        pass
    if pid_alive(pid):
        print(f"[fail] pid={pid} still alive after forced stop", file=sys.stderr)
        return 1
    print(f"[ok] stopped pid={pid}" + (" (forced after grace period)" if forced else " (graceful)"))
    return 0


def serve_foreground() -> int:
    """Run proxy in this process (launcher/root task calls this)."""
    exe = runtime_python(windowless=False)
    args = [exe, PROXY_SCRIPT]
    if "--no-tray" not in sys.argv:
        pass
    try:
        return subprocess.call(args, cwd=ROOT, env=_child_env())
    except KeyboardInterrupt:
        return 0


def test_translation(text: str = "That's called PTSD, anon. 4chan slang is wild.") -> int:
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "user",
             "content": "请将以下英文翻译为自然中文口语，只输出译文：\n\n" + text},
        ],
        "temperature": 0.0,
        "chat_template_kwargs": {"enable_thinking": False},
    }
    req = urllib.request.Request(
        f"{base_url()}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            obj = json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        print(f"[fail] HTTP {e.code}: {e.read()[:300]!r}", file=sys.stderr)
        return 1
    except Exception as e:
        print(f"[fail] {e}", file=sys.stderr)
        return 1
    try:
        out = obj["choices"][0]["message"]["content"].strip()
    except Exception:
        print(f"[fail] unexpected response: {json.dumps(obj)[:300]}", file=sys.stderr)
        return 1
    print(f"[ok] {time.time()-t0:.2f}s -> {out}")
    return 0


def config_dict() -> dict:
    return {
        "provider": "custom-openai",
        "api_url": base_url() + "/chat/completions",
        "base_url": base_url(),
        "model": MODEL,
        "api_key": "index",
        "note": "API Key can be anything non-empty; the local proxy does not check it.",
        "immersive_translate": {
            "服务": "自定义 OpenAI 兼容",
            "API URL": base_url(),
            "模型": MODEL,
            "API Key": "index",
        },
    }


def config_write(directory: str | None) -> int:
    target_dir = directory or data_dir()
    os.makedirs(target_dir, exist_ok=True)
    path = os.path.join(target_dir, "immersive-translate.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(config_dict(), f, ensure_ascii=False, indent=2)
    print(f"[ok] wrote {path}")
    print_config()
    return 0


def print_config() -> None:
    c = config_dict()
    print("=" * 52)
    print("沉浸式翻译 (Immersive Translate) 接入配置")
    print("=" * 52)
    print(f"  翻译服务 : 自定义 (OpenAI 兼容)")
    print(f"  API URL  : {c['base_url']}")
    print(f"  模型     : {c['model']}")
    print(f"  API Key  : {c['api_key']}  (任意非空)")
    print("=" * 52)


def main(argv: list[str] | None = None) -> int:
    for _stream in (sys.stdout, sys.stderr):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "status"
    if cmd == "status":
        pid = read_pid()
        print(f"url={base_url()} port_open={http_ready()} models_ok={models_ok()} pid={pid} alive={pid_alive(pid)}")
        print(f"data_dir={data_dir()}")
        return 0 if models_ok() else 1
    if cmd == "start":
        return start()
    if cmd == "stop":
        return stop()
    if cmd == "restart":
        stop()
        return start()
    if cmd == "serve":
        return serve_foreground()
    if cmd == "test":
        return test_translation(argv[1] if len(argv) > 1 else "That's called PTSD, anon.")
    if cmd == "config":
        print_config()
        return 0
    if cmd == "config-write":
        return config_write(argv[1] if len(argv) > 1 else None)
    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
