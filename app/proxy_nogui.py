"""Headless launcher for call_api.py --serve (pythonw-compatible).

Why this wrapper exists
-----------------------
1. pythonw.exe has no console, so sys.stdout / sys.stderr are invalid handles.
   call_api.py prints a startup banner and logs every request via
   sys.stderr.write(); under pythonw that raises and breaks responses. Both
   streams are redirected to proxy.log.
2. call_api.py logs the first 64 chars of source and translated text into
   translation.log (see _extract_source / _extract_target).
3. Connection pooling / keep-alive: urllib.request.urlopen opens a new TLS
   connection for every request and asks upstream to close it. That costs a
   full TCP+TLS handshake (~175ms measured) per request and hammers the
   upstream with connection churn. This wrapper replaces urlopen with a small
   thread-safe pool of persistent HTTPS connections, so concurrent page
   translation reuses warm sockets instead of re-handshaking.

The upstream call_api.py is left completely untouched.
"""
import atexit
import http.client
import http.server
import json
import os
import queue
import runpy
import ssl
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(BASE, "inference", "llm", "call_api.py")


def _resolve_data_dir():
    """Pick a writable directory for logs, setting.txt and the pid file.

    Priority: INDEX_TRANSLATE_DATA_DIR env > BASE if writable > LOCALAPPDATA.
    Installed builds live under %LOCALAPPDATA%\\Programs, so their data goes
    to %LOCALAPPDATA%\\IndexTranslate and survives upgrades/uninstalls.
    """
    env = os.environ.get("INDEX_TRANSLATE_DATA_DIR", "").strip()
    if env:
        os.makedirs(env, exist_ok=True)
        return env
    fallback = os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"),
        "IndexTranslate",
    )
    # Installed layout (…\Programs\IndexTranslate\app): keep user data and
    # logs outside the install directory so upgrades/uninstalls never erase them.
    if os.path.isfile(os.path.join(BASE, os.pardir, "runtime", "python", "pythonw.exe")):
        os.makedirs(fallback, exist_ok=True)
        return fallback
    try:
        probe = os.path.join(BASE, ".write_test")
        with open(probe, "w") as f:
            f.write("x")
        os.remove(probe)
        return BASE
    except OSError:
        os.makedirs(fallback, exist_ok=True)
        return fallback


DATA_DIR = _resolve_data_dir()
LOG = os.path.join(DATA_DIR, "proxy.log")
TRANS_LOG = os.path.join(DATA_DIR, "translation.log")
SETTINGS = os.path.join(DATA_DIR, "setting.txt")
BASE_SETTINGS = os.path.join(BASE, "setting.txt")
PID_FILE = os.path.join(DATA_DIR, "proxy.pid")
def _resolve_port() -> int:
    """Effective port: env override > port= in setting.txt > 8080."""
    env = os.environ.get("INDEX_TRANSLATE_PORT", "").strip()
    if env:
        try:
            n = int(env)
            if 1024 <= n <= 65535:
                return n
        except ValueError:
            pass
    for p in (SETTINGS, BASE_SETTINGS):
        try:
            with open(p, encoding="utf-8-sig") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#") or line.startswith(";"):
                        continue
                    if "=" in line:
                        k, v = line.split("=", 1)
                        if k.strip().lower() == "port":
                            n = int(v.strip())
                            if 1024 <= n <= 65535:
                                return n
        except (OSError, ValueError):
            continue
    return 8080


PORT = _resolve_port()
HOST = os.environ.get("INDEX_TRANSLATE_HOST", "127.0.0.1") or "127.0.0.1"

log = open(LOG, "a", encoding="utf-8", buffering=1)
tlog = open(TRANS_LOG, "a", encoding="utf-8", buffering=1)
_tlock = threading.Lock()

DEFAULT_LIMIT = 64
MIN_LIMIT = 1
MAX_LIMIT = 100000


def _read_limit():
    """Read char limit from setting.txt on every use (hot-reload, no restart).

    Supported lines in setting.txt:
        limit=64           # key=value (case-insensitive, spaces ok)
        log_char_limit=64  # alias
        # comments and blank lines are ignored
    Plain integers on a line (e.g. just '128') are also accepted.
    Falls back to DEFAULT_LIMIT when the file is missing/invalid.
    """
    for path in (SETTINGS, BASE_SETTINGS):
        try:
            with open(path, encoding="utf-8") as f:
                for raw in f:
                    line = raw.strip()
                    if not line or line.startswith("#") or line.startswith(";"):
                        continue
                    val = None
                    if "=" in line:
                        key, val = line.split("=", 1)
                        key = key.strip().lower()
                        if key not in ("limit", "log_char_limit", "char_limit"):
                            continue
                        val = val.strip()
                    else:
                        val = line
                    try:
                        n = int(val)
                    except (TypeError, ValueError):
                        continue
                    if MIN_LIMIT <= n <= MAX_LIMIT:
                        return n
        except OSError:
            continue
    return DEFAULT_LIMIT

# ---------------------------------------------------------------------------
# translation log helpers
# ---------------------------------------------------------------------------


def _summarize(text):
    """First N characters (N from setting.txt, hot-reloaded), single line."""
    if not isinstance(text, str):
        text = str(text)
    text = "".join(ch if ch.isprintable() else " " for ch in text)
    text = " ".join(text.split())
    return text[:_read_limit()]


def _extract_source(data):
    """Extract user/source text from a chat/completions or responses payload."""
    if not data:
        return ""
    try:
        payload = json.loads(data.decode("utf-8", errors="replace"))
    except Exception:
        return ""
    inp = payload.get("input")
    if isinstance(inp, str):
        return _summarize(inp)
    if isinstance(inp, list):
        parts = []
        for item in inp:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                c = item.get("content")
                if isinstance(c, str):
                    parts.append(c)
                elif isinstance(c, list):
                    for p in c:
                        if isinstance(p, dict) and isinstance(p.get("text"), str):
                            parts.append(p["text"])
        if parts:
            return _summarize("\n".join(parts))
    msgs = payload.get("messages")
    if isinstance(msgs, list):
        texts = []
        for m in msgs:
            if isinstance(m, dict) and m.get("role") == "user":
                c = m.get("content")
                if isinstance(c, str):
                    texts.append(c)
                elif isinstance(c, list):
                    for p in c:
                        if isinstance(p, dict) and isinstance(p.get("text"), str):
                            texts.append(p["text"])
        if texts:
            return _summarize("\n".join(texts))
    prompt = payload.get("prompt")
    if prompt:
        return _summarize(prompt)
    return ""


def _extract_target(chunks):
    """Extract translated text from accumulated upstream response bytes."""
    raw = b"".join(chunks).decode("utf-8", errors="replace")
    texts = []
    if "data:" in raw:
        for line in raw.splitlines():
            line = line.strip()
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if not data or data == "[DONE]":
                continue
            try:
                obj = json.loads(data)
            except Exception:
                continue
            for ch in obj.get("choices", []):
                d = ch.get("delta") or {}
                if isinstance(d.get("content"), str):
                    texts.append(d["content"])
                m = ch.get("message") or {}
                if isinstance(m.get("content"), str):
                    texts.append(m["content"])
            for out in obj.get("output", []):
                for c in out.get("content", []):
                    if isinstance(c, dict) and isinstance(c.get("text"), str):
                        texts.append(c["text"])
    if texts:
        return _summarize("".join(texts))
    try:
        obj = json.loads(raw)
        for ch in obj.get("choices", []):
            m = ch.get("message") or {}
            if isinstance(m.get("content"), str):
                texts.append(m["content"])
        for out in obj.get("output", []):
            for c in out.get("content", []):
                if isinstance(c, dict) and isinstance(c.get("text"), str):
                    texts.append(c["text"])
    except Exception:
        pass
    return _summarize("".join(texts)) if texts else ""


# ---------------------------------------------------------------------------
# persistent connection pool
# ---------------------------------------------------------------------------

_SSL_CTX = ssl.create_default_context()


class _ConnPool:
    """Keep-alive HTTPS connection pool for one upstream host.

    Design note: reuse is the goal, blocking is not. A hard cap on live
    connections turns peak concurrency into 502s, so this pool is *soft*:

    * up to ``maxsize`` idle connections are kept warm for reuse;
    * if every kept connection is busy, a fresh one is opened on demand and
      closed after use (series of requests still reuse warm sockets);
    * nothing ever waits on a semaphore, so a burst can never fail.
    """

    def __init__(self, host, port=443, maxsize=16, timeout=180, max_idle_age=30):
        self.host = host
        self.port = port
        self.timeout = timeout
        self.maxsize = maxsize
        # Keep-alive sockets go stale when an upstream closes an idle connection.
        # Anything idle longer than this is discarded instead of being reused.
        self.max_idle_age = max_idle_age
        self._q = queue.LifoQueue()
        self._lock = threading.Lock()
        self.created = 0
        self.reused = 0
        self.closed = 0

    def _new(self):
        conn = http.client.HTTPSConnection(
            self.host, self.port, context=_SSL_CTX, timeout=self.timeout
        )
        conn.connect()
        conn._it_idle_since = time.monotonic()
        with self._lock:
            self.created += 1
        return conn

    def fresh(self):
        """Always open a brand-new connection (used by stale-socket retries)."""
        return self._new()

    def acquire(self, timeout=10):
        """Return a connection. Never blocks: opens one when none are idle."""
        while True:
            try:
                conn = self._q.get_nowait()
            except queue.Empty:
                return self._new()
            age = time.monotonic() - getattr(conn, "_it_idle_since", 0)
            if conn.sock is None or age > self.max_idle_age:
                self.discard(conn)
                continue
            with self._lock:
                self.reused += 1
            return conn

    def release(self, conn):
        """Return a healthy connection; close it when the pool is full."""
        if conn.sock is None:
            self.discard(conn)
            return
        if self._q.qsize() >= self.maxsize:
            self.discard(conn)
            return
        conn._it_idle_since = time.monotonic()
        self._q.put_nowait(conn)

    def discard(self, conn):
        try:
            conn.close()
        except Exception:
            pass
        with self._lock:
            self.closed += 1


_pools = {}
_pools_lock = threading.Lock()


def _pool_for(scheme, host, port, timeout):
    key = (scheme, host, port)
    with _pools_lock:
        pool = _pools.get(key)
        if pool is None:
            pool = _ConnPool(host, port, maxsize=16, timeout=timeout)
            _pools[key] = pool
        return pool


def pool_stats():
    """Snapshot of pool activity (used by the self-test / diagnostics)."""
    with _pools_lock:
        pools = list(_pools.items())
    out = {}
    for key, pool in pools:
        out[f'{key[1]}:{key[2]}'] = {
            'created': pool.created,
            'reused': pool.reused,
            'closed': pool.closed,
            'idle': pool._q.qsize(),
        }
    return out


# ---------------------------------------------------------------------------
# response wrapper (log + return socket to pool)
# ---------------------------------------------------------------------------


class _PooledResponse:
    """Wraps http.client.HTTPResponse; logs the body and recycles the socket."""

    def __init__(self, conn, resp, sink, source, pool):
        object.__setattr__(self, "_conn", conn)
        object.__setattr__(self, "_resp", resp)
        object.__setattr__(self, "_sink", sink)
        object.__setattr__(self, "_source", source)
        object.__setattr__(self, "_pool", pool)
        object.__setattr__(self, "_finished", False)
        object.__setattr__(self, "_logged", False)

    # -- passthrough for .headers / .code / .status / .will_close ...
    def __getattr__(self, name):
        d = object.__getattribute__(self, "__dict__")
        if "_resp" not in d:
            raise AttributeError(name)
        return getattr(d["_resp"], name)

    def _write_log(self):
        if self.__dict__.get("_logged"):
            return
        object.__setattr__(self, "_logged", True)
        try:
            target = _extract_target(self.__dict__["_sink"])
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            with _tlock:
                tlog.write(f"[{ts}] SRC: {self.__dict__['_source']!r} | DST: {target!r}\n")
                tlog.flush()
        except Exception:
            pass

    def _finish(self, reusable):
        if self.__dict__.get("_finished"):
            return
        object.__setattr__(self, "_finished", True)
        self._write_log()
        conn = self.__dict__["_conn"]
        pool = self.__dict__["_pool"]
        resp = self.__dict__.get("_resp")
        try:
            keep = reusable and resp is not None and not getattr(resp, "will_close", True)
        except Exception:
            keep = False
        if keep:
            pool.release(conn)
        else:
            pool.discard(conn)

    # -- body readers ------------------------------------------------------
    def read1(self, n=-1):
        resp = self.__dict__["_resp"]
        data = resp.read1(n) if n is not None and n >= 0 else resp.read1()
        if data:
            self.__dict__["_sink"].append(data)
            return data
        self._finish(reusable=True)
        return data

    def read(self, n=-1):
        resp = self.__dict__["_resp"]
        data = resp.read(n)
        if data:
            self.__dict__["_sink"].append(data)
            return data
        self._finish(reusable=True)
        return data

    def close(self):
        if self.__dict__.get("_finished"):
            return
        # Body not fully consumed -> the socket cannot be reused.
        self._finish(reusable=False)

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


# ---------------------------------------------------------------------------
# urlopen replacement
# ---------------------------------------------------------------------------

_orig_urlopen = urllib.request.urlopen

# Errors that mean "the pooled socket went stale while idle" or the upstream
# dropped the connection. Any of these must trigger a retry on a *fresh*
# socket, because every other pooled socket may have gone stale at the same
# time (upstream idle timeouts close them as a batch).
_STALE = (
    http.client.RemoteDisconnected,
    http.client.CannotSendRequest,
    http.client.BadStatusLine,
    http.client.IncompleteRead,
    ConnectionResetError,
    ConnectionAbortedError,
    BrokenPipeError,
    TimeoutError,
    ssl.SSLError,
    OSError,
)
def _pooled_urlopen(req, *args, **kwargs):
    url = req.full_url if hasattr(req, "full_url") else req.get_full_url()
    parsed = urllib.parse.urlsplit(url)
    scheme = (parsed.scheme or "https").lower()
    if scheme not in ("https", "http") or not parsed.hostname:
        # Anything unexpected: fall back to stock behaviour.
        resp = _orig_urlopen(req, *args, **kwargs)
        return _LoggedLegacy(resp, _extract_source(getattr(req, "data", None)))

    port = parsed.port or (443 if scheme == "https" else 80)
    timeout = kwargs.get("timeout") or (args[0] if args else None) or 180
    pool = _pool_for(scheme, parsed.hostname, port, timeout)

    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query

    data = req.data
    method = req.get_method()

    headers = {}
    for k, v in req.header_items():
        if k.lower() in ("connection", "host", "content-length"):
            continue
        headers[k] = v
    headers["Connection"] = "keep-alive"

    source = _extract_source(data)
    last_err = None
    # The first attempt may reuse a warm socket. Every retry MUST use a fresh
    # connection: retrying with another pooled socket just burns the attempt
    # budget when several idle sockets were closed by the upstream together.
    for attempt in range(4):
        conn = pool.acquire() if attempt == 0 else pool.fresh()
        try:
            conn.request(method, path, body=data, headers=headers)
            resp = conn.getresponse()
            return _PooledResponse(conn, resp, [], source, pool)
        except _STALE as e:
            # Stale socket: discard it, then retry on a freshly opened one.
            last_err = e
            pool.discard(conn)
            if attempt == 3:
                raise
            continue
        except (http.client.HTTPException, OSError) as e:
            last_err = e
            pool.discard(conn)
            raise
    raise last_err  # pragma: no cover


class _LoggedLegacy:
    """Fallback wrapper for non-pooled paths (kept simple, no reuse)."""

    def __init__(self, resp, source):
        self._resp = resp
        self._sink = []
        self._source = source
        self._logged = False

    def __getattr__(self, name):
        return getattr(self._resp, name)

    def read1(self, n=-1):
        d = self._resp.read1(n)
        if d:
            self._sink.append(d)
        return d

    def read(self, n=-1):
        d = self._resp.read(n)
        if d:
            self._sink.append(d)
        return d

    def _write_log(self):
        if self._logged:
            return
        self._logged = True
        try:
            ts = time.strftime("%Y-%m-%d %H:%M:%S")
            with _tlock:
                tlog.write(f"[{ts}] SRC: {self._source!r} | DST: {_extract_target(self._sink)!r}\n")
                tlog.flush()
        except Exception:
            pass

    def close(self):
        self._write_log()
        try:
            self._resp.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()
        return False


def _stats_loop():
    """Log pool counters periodically so reuse is observable in proxy.log."""
    last = {}
    while True:
        try:
            time.sleep(30)
            stats = pool_stats()
            for host, s in stats.items():
                prev = last.get(host)
                if prev != s:
                    log.write(
                        f'[pool] {host} created={s["created"]} reused={s["reused"]} '
                        f'closed={s["closed"]} idle={s["idle"]}\n'
                    )
                    log.flush()
                    last[host] = dict(s)
        except Exception:
            pass


def _warm_up():
    """Pre-open a few TLS connections so the first request is already fast."""
    try:
        pool = _pool_for("https", "index-translate.bilibili.com", 443, 180)
        warm = []
        for _ in range(4):
            try:
                warm.append(pool.acquire())
            except Exception:
                break
        for c in warm:
            pool.release(c)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# bootstrap
# ---------------------------------------------------------------------------


class Tee:
    def __init__(self, *streams):
        self.streams = streams

    def write(self, s):
        for st in self.streams:
            try:
                st.write(s)
            except Exception:
                pass

    def flush(self):
        for st in self.streams:
            try:
                st.flush()
            except Exception:
                pass


sys.stdout = Tee(log)
sys.stderr = Tee(log)
urllib.request.urlopen = _pooled_urlopen

# PID marker so the tray/installer can find and stop this instance.
try:
    with open(PID_FILE, "w", encoding="utf-8") as _pf:
        _pf.write(str(os.getpid()))
except OSError:
    pass


def _remove_pid():
    try:
        with open(PID_FILE, encoding="utf-8") as _pf:
            if _pf.read().strip() == str(os.getpid()):
                os.remove(PID_FILE)
    except OSError:
        pass


atexit.register(_remove_pid)

# ---------------------------------------------------------------------------
# graceful stop: listen for the named Win32 stop event owned by this data dir
# ---------------------------------------------------------------------------

def _create_stop_event():
    """Create the named manual-reset stop event; return (kernel32, handle) or None."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateEventW.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        handle = kernel32.CreateEventW(None, True, False, _stop_event_name())
        if not handle:
            return None
        return kernel32, handle
    except Exception:
        return None


def _stop_event_name():
    raw = os.environ.get("INDEX_TRANSLATE_STOP_EVENT", "").strip()
    if raw:
        return raw
    import hashlib
    d = os.path.normcase(os.path.abspath(DATA_DIR))
    return "Local\\IndexTranslateStop-" + hashlib.sha1(d.encode("utf-8", "replace")).hexdigest()[:16]


_orig_serve_forever = http.server.ThreadingHTTPServer.serve_forever


def _serve_forever_with_stop(self, poll_interval=0.5):
    """Same as serve_forever, but a watcher thread calls shutdown() on stop signal."""
    ev = _create_stop_event()
    if ev is not None:
        kernel32, handle = ev

        def _watch():
            try:
                while True:
                    if kernel32.WaitForSingleObject(handle, 250) == 0:
                        # shutdown() must run on a different thread than serve_forever.
                        try:
                            self.shutdown()
                        except Exception:
                            pass
                        return
            except Exception:
                return

        threading.Thread(target=_watch, name="stop-watcher", daemon=True).start()
    return _orig_serve_forever(self, poll_interval=poll_interval)


http.server.ThreadingHTTPServer.serve_forever = _serve_forever_with_stop
http.server.HTTPServer.serve_forever = _serve_forever_with_stop

sys.argv = [SCRIPT, "--serve", str(PORT), "--host", HOST]
try:
    if BASE_SETTINGS != SETTINGS and not os.path.exists(SETTINGS):
        with open(BASE_SETTINGS, "rb") as _src, open(SETTINGS, "wb") as _dst:
            _dst.write(_src.read())
except OSError:
    pass

threading.Thread(target=_warm_up, daemon=True).start()
threading.Thread(target=_stats_loop, daemon=True).start()

try:
    runpy.run_path(SCRIPT, run_name="__main__")
except SystemExit:
    pass
except Exception:
    traceback.print_exc(file=log)
