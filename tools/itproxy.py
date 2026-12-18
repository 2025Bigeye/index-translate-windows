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

TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(TOOLS_DIR)
APP_DIR = os.path.join(ROOT, "app")
RUNTIME_PY = os.path.join(ROOT, "runtime", "python")
PROXY_SCRIPT = os.path.join(APP_DIR, "proxy_nogui.py")
CALL_API = os.path.join(APP_DIR, "inference", "llm", "call_api.py")

MODEL = "Index-Translate-35B-A3B"
HOST = "127.0.0.1"


def data_dir() -> str:
    env = os.environ.get("INDEX_TRANSLATE_DATA_DIR", "").strip()
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "IndexTranslate")
    os.makedirs(base, exist_ok=True)
    return base


def port() -> int:
    try:
        return int(os.environ.get("INDEX_TRANSLATE_PORT", "8080") or 8080)
    except ValueError:
        return 8080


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
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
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


def models_ok(timeout: float = 3.0) -> bool:
    try:
        req = urllib.request.Request(f"{base_url()}/models")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200 and b"Index-Translate" in r.read()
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


def stop() -> int:
    pid = read_pid()
    if not pid_alive(pid):
        # fall back: find pythonw running proxy_nogui.py
        try:
            out = subprocess.run(
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name='pythonw.exe' OR Name='python.exe'\" | "
                 "Where-Object { $_.CommandLine -like '*proxy_nogui.py*' } | "
                 "ForEach-Object { $_.ProcessId }"],
                capture_output=True, text=True, timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
            for line in out.split():
                if line.strip().isdigit():
                    pid = int(line)
                    break
        except Exception:
            pass
    if not pid_alive(pid):
        print("[info] not running")
        return 0
    try:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"],
                       capture_output=True, timeout=15,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as e:
        print(f"[fail] could not stop pid={pid}: {e}", file=sys.stderr)
        return 1
    for _ in range(30):
        if not http_ready(0.3):
            break
        time.sleep(0.2)
    try:
        os.remove(pid_file())
    except OSError:
        pass
    print(f"[ok] stopped pid={pid}")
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
