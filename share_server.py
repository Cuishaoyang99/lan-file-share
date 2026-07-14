"""
HTTP 文件分享服务（标准库）。由 app.py 或 share_launcher 启动；运行时配置通过 Runtime 注入。
"""
from __future__ import annotations

import json
import os
import re
import socket
import sys
import tempfile
import threading
import time
import zipfile
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import BinaryIO
from urllib.parse import parse_qs, quote, unquote, urlparse

_SERVER_LOCK = threading.Lock()
_SERVER: ThreadingHTTPServer | None = None


@dataclass
class Runtime:
    app_dir: Path
    shared_dir: Path
    port: int
    max_upload_mb: int
    log_path: Path

    @property
    def max_body(self) -> int:
        return max(1, self.max_upload_mb) * 1024 * 1024


_ACTIVE: Runtime | None = None


def set_active_runtime(rt: Runtime) -> None:
    global _ACTIVE
    _ACTIVE = rt


def active() -> Runtime:
    if _ACTIVE is None:
        raise RuntimeError("服务未初始化")
    return _ACTIVE


def _log(msg: str) -> None:
    try:
        rt = active()
        line = time.strftime("%Y-%m-%d %H:%M:%S ") + msg
        try:
            with rt.log_path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass
        try:
            out = sys.stdout
            if out is not None and getattr(out, "isatty", lambda: False)():
                print(line, flush=True)
        except OSError:
            pass
    except RuntimeError:
        pass


def _safe_join(name: str) -> Path | None:
    if not name or name.startswith("/"):
        return None
    name = unquote(name)
    base = active().shared_dir.resolve()
    candidate = (base / name).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    return candidate


def _sanitize_rel_upload_path(raw: str) -> str | None:
    if not raw or "\x00" in raw:
        return None
    s = unquote(raw.replace("\\", "/")).strip("/")
    if not s:
        return None
    parts = s.split("/")
    for p in parts:
        if not p or p in (".", "..") or p.startswith("."):
            return None
    if len(parts[0]) == 2 and parts[0][1] == ":":
        return None
    return "/".join(parts)


def _write_upload_under_shared(rel: str, data: bytes) -> Path | None:
    base = active().shared_dir.resolve()
    parts = rel.split("/")
    parent = base
    for seg in parts[:-1]:
        parent = parent / seg
    leaf = parts[-1]
    try:
        parent.mkdir(parents=True, exist_ok=True)
    except OSError:
        return None
    dest = _unique_dest(parent, leaf)
    try:
        dest.write_bytes(data)
    except OSError:
        return None
    try:
        return dest.relative_to(base)
    except ValueError:
        return None


def _unique_dest(parent: Path, name: str) -> Path:
    parent = parent.resolve()
    candidate = parent / name
    if not candidate.exists():
        return candidate
    stem = Path(name).stem
    suffix = Path(name).suffix
    n = 1
    while True:
        alt = parent / f"{stem} ({n}){suffix}"
        if not alt.exists():
            return alt
        n += 1


def _boundary_from_content_type(content_type: str) -> bytes | None:
    for piece in content_type.split(";"):
        piece = piece.strip()
        low = piece.lower()
        if low.startswith("boundary="):
            raw = piece.split("=", 1)[1].strip()
            if raw[:1] == raw[-1:] == '"':
                raw = raw[1:-1]
            return raw.encode("utf-8")
    return None


def _parse_disposition(cd: str) -> tuple[str | None, str | None]:
    name_m = re.search(r'\bname="([^"]+)"', cd, re.I)
    if not name_m:
        name_m = re.search(r"\bname=([^;\s]+)", cd, re.I)
    name = name_m.group(1).strip().strip('"') if name_m else None

    fn_m = re.search(r"filename\*=(?:UTF-8''|utf-8'')([^;\s]+)", cd, re.I)
    if fn_m:
        return name, unquote(fn_m.group(1).strip().strip('"'))
    fn_m = re.search(r'filename="([^"]*)"', cd, re.I)
    if fn_m:
        return name, fn_m.group(1)
    fn_m = re.search(r"filename=([^;\r\n]+)", cd, re.I)
    if fn_m:
        return name, fn_m.group(1).strip().strip('"')
    return name, None


def _parse_multipart_files(body: bytes, content_type: str) -> list[tuple[str, bytes]]:
    boundary = _boundary_from_content_type(content_type)
    if not boundary:
        return []
    delim = b"--" + boundary
    chunks = body.split(delim)
    out: list[tuple[str, bytes]] = []
    for chunk in chunks:
        chunk = chunk.lstrip(b"\r\n")
        if not chunk or chunk == b"--":
            continue
        sep = b"\r\n\r\n"
        idx = chunk.find(sep)
        if idx == -1:
            continue
        headers_raw = chunk[:idx].decode("utf-8", errors="replace")
        raw_body = chunk[idx + len(sep) :]
        if raw_body.endswith(b"\r\n"):
            raw_body = raw_body[:-2]
        cd = ""
        for line in headers_raw.split("\r\n"):
            if line.lower().startswith("content-disposition:"):
                cd = line.split(":", 1)[1].strip()
                break
        if "form-data" not in cd.lower():
            continue
        part_name, filename = _parse_disposition(cd)
        if part_name != "file" or not filename:
            continue
        out.append((filename, raw_body))
    return out


def _content_disposition_attachment(name: str) -> str:
    safe = name.replace('"', "'")
    try:
        safe.encode("ascii")
        return f'attachment; filename="{safe}"'
    except UnicodeEncodeError:
        pass
    ascii_fallback = name.encode("ascii", "replace").decode("ascii")
    enc = quote(name, safe="")
    return f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{enc}'


def _browse_resolve(rel: str) -> Path | None:
    base = active().shared_dir.resolve()
    if not base.is_dir():
        return None
    raw = unquote(rel or "").strip().replace("\\", "/")
    if not raw or raw == ".":
        return base
    parts = [p for p in raw.strip("/").split("/") if p and p != "."]
    for p in parts:
        if p == ".." or p.startswith("."):
            return None
    candidate = (base.joinpath(*parts)).resolve()
    try:
        candidate.relative_to(base)
    except ValueError:
        return None
    if not candidate.is_dir():
        return None
    return candidate


def _list_dir_entries(dirpath: Path) -> list[dict]:
    base = active().shared_dir.resolve()
    rows: list[dict] = []
    for p in sorted(dirpath.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if p.name.startswith("."):
            continue
        try:
            rel_pos = p.relative_to(base).as_posix()
        except ValueError:
            continue
        st = p.stat()
        if p.is_dir():
            rows.append({"name": p.name, "type": "dir", "path": rel_pos, "mtime": int(st.st_mtime)})
        else:
            rows.append(
                {
                    "name": p.name,
                    "type": "file",
                    "path": rel_pos,
                    "size": st.st_size,
                    "mtime": int(st.st_mtime),
                }
            )
    return rows


def _build_folder_zip(folder: Path, share_base: Path) -> Path | None:
    """将 folder 下所有文件（递归）打成 zip，压缩包内路径相对于 folder；跳过隐藏路径段。"""
    share_base = share_base.resolve()
    folder = folder.resolve()
    try:
        folder.relative_to(share_base)
    except ValueError:
        return None
    if not folder.is_dir():
        return None
    try:
        fd, tmp_name = tempfile.mkstemp(suffix=".zip")
        os.close(fd)
        tmp_path = Path(tmp_name)
    except OSError:
        return None
    try:
        with zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for p in sorted(folder.rglob("*")):
                if not p.is_file():
                    continue
                try:
                    rel_share = p.relative_to(share_base)
                except ValueError:
                    continue
                if any(part.startswith(".") for part in rel_share.parts):
                    continue
                try:
                    arc = p.relative_to(folder).as_posix()
                except ValueError:
                    continue
                if any(part.startswith(".") for part in Path(arc).parts):
                    continue
                try:
                    zf.write(p, arc)
                except OSError:
                    continue
        return tmp_path
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def _list_share_files() -> list[dict]:
    if not active().shared_dir.is_dir():
        return []
    base = active().shared_dir.resolve()
    rows: list[dict] = []
    for p in sorted(base.rglob("*"), key=lambda x: str(x).lower()):
        if not p.is_file():
            continue
        try:
            rel = p.relative_to(base)
        except ValueError:
            continue
        if any(part.startswith(".") for part in rel.parts):
            continue
        st = p.stat()
        rows.append({"name": rel.as_posix(), "size": st.st_size, "mtime": int(st.st_mtime)})
    return rows


def _lan_ips() -> list[str]:
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            ip = info[4][0]
            if ip.startswith("127."):
                continue
            if ":" in ip:
                continue
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


class _DaemonThreadingServer(ThreadingHTTPServer):
    daemon_threads = True


class ShareHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:
        if os.environ.get("SHARE_SERVER_VERBOSE"):
            _log("%s - %s" % (self.address_string(), format % args))

    def _send_json(self, status: int, obj: object) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        content_type: str,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for k, v in extra_headers or []:
            self.send_header(k, v)
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, download_name: str) -> None:
        size = path.stat().st_size
        cd = _content_disposition_attachment(download_name)
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(size))
        self.send_header("Content-Disposition", cd)
        self.send_header("Connection", "close")
        self.end_headers()
        with path.open("rb") as f:
            self._copyfileobj(f, self.wfile, size)

    def _copyfileobj(self, src: BinaryIO, dst: BinaryIO, length: int, bufsize: int = 1024 * 256) -> None:
        left = length
        while left > 0:
            n = min(bufsize, left)
            chunk = src.read(n)
            if not chunk:
                break
            dst.write(chunk)
            left -= len(chunk)

    def do_GET(self) -> None:
        rt = active()
        parsed = urlparse(self.path)
        path = parsed.path or "/"
        if path in ("/", "/index.html"):
            index_path = rt.app_dir / "index.html"
            if not index_path.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "index.html 缺失"})
                return
            body = index_path.read_bytes()
            self._send_bytes(HTTPStatus.OK, body, "text/html; charset=utf-8")
            return
        if path == "/api/files":
            self._send_json(HTTPStatus.OK, {"files": _list_share_files()})
            return
        if path == "/api/browse":
            rt.shared_dir.mkdir(parents=True, exist_ok=True)
            q = parse_qs(parsed.query or "")
            rel = (q.get("path") or [""])[0]
            target = _browse_resolve(rel)
            if target is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "路径无效或不是文件夹"})
                return
            base = rt.shared_dir.resolve()
            entries = _list_dir_entries(target)
            if target.resolve() == base.resolve():
                payload = {"entries": entries, "parent": None, "current": ""}
            else:
                pr = target.parent.relative_to(base)
                parent_str = "" if str(pr) == "." else pr.as_posix()
                payload = {
                    "entries": entries,
                    "parent": parent_str,
                    "current": target.relative_to(base).as_posix(),
                }
            self._send_json(HTTPStatus.OK, payload)
            return
        if path == "/api/download-folder":
            q = parse_qs(parsed.query or "")
            rel = (q.get("path") or [""])[0]
            target = _browse_resolve(rel)
            if target is None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": "路径无效或不是文件夹"})
                return
            base = rt.shared_dir.resolve()
            tmp = _build_folder_zip(target, base)
            if tmp is None:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)
                return
            zip_name = target.name + ".zip"
            try:
                self._send_file(tmp, zip_name)
            except OSError:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)
            finally:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    pass
            return
        if path.startswith("/download/"):
            rel = path[len("/download/") :].lstrip("/")
            target = _safe_join(rel)
            if target is None or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            try:
                disp_name = target.relative_to(rt.shared_dir.resolve()).as_posix()
            except ValueError:
                disp_name = target.name
            try:
                self._send_file(target, disp_name)
            except OSError:
                self.send_error(HTTPStatus.INTERNAL_SERVER_ERROR)
            return
        self.send_error(HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        rt = active()
        parsed = urlparse(self.path)
        if parsed.path != "/api/upload":
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        cl = self.headers.get("Content-Length")
        if not cl or not cl.isdigit():
            self._send_json(HTTPStatus.LENGTH_REQUIRED, {"error": "缺少 Content-Length"})
            return
        length = int(cl)
        if length > rt.max_body:
            self._send_json(
                HTTPStatus.REQUEST_ENTITY_TOO_LARGE,
                {"error": f"上传总大小超过限制（{rt.max_upload_mb} MB）"},
            )
            return
        ctype = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in ctype.lower():
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "需要 multipart/form-data"})
            return
        body = self.rfile.read(length)
        rt.shared_dir.mkdir(parents=True, exist_ok=True)
        pairs = _parse_multipart_files(body, ctype)
        if not pairs:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "未选择文件"})
            return
        saved: list[str] = []
        skipped: list[str] = []
        for raw_name, file_bytes in pairs:
            rel = _sanitize_rel_upload_path(raw_name)
            if rel is None:
                skipped.append(raw_name)
                continue
            out = _write_upload_under_shared(rel, file_bytes)
            if out is None:
                skipped.append(raw_name)
                continue
            saved.append(out.as_posix())
        if not saved and skipped:
            self._send_json(
                HTTPStatus.BAD_REQUEST,
                {"error": "没有合法文件可保存（已忽略隐藏名或非法路径）"},
            )
            return
        self._send_json(HTTPStatus.CREATED, {"ok": True, "saved": saved, "skipped": skipped})


def serve_forever_console(rt: Runtime) -> None:
    set_active_runtime(rt)
    rt.shared_dir.mkdir(parents=True, exist_ok=True)
    _log("服务启动 共享目录=%s 端口=%s" % (rt.shared_dir, rt.port))
    _log("本机 http://127.0.0.1:%s/" % rt.port)
    for ip in _lan_ips():
        _log("局域网 http://%s:%s/" % (ip, rt.port))
    server = _DaemonThreadingServer(("0.0.0.0", rt.port), ShareHandler)
    global _SERVER
    with _SERVER_LOCK:
        _SERVER = server
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _log("服务已停止")
    finally:
        server.server_close()
        with _SERVER_LOCK:
            _SERVER = None


def start_server_background(rt: Runtime) -> ThreadingHTTPServer:
    """在后台线程启动 HTTP 服务；返回 server 对象供 shutdown。"""
    set_active_runtime(rt)
    rt.shared_dir.mkdir(parents=True, exist_ok=True)
    _log("服务启动 共享目录=%s 端口=%s" % (rt.shared_dir, rt.port))
    _log("本机 http://127.0.0.1:%s/" % rt.port)
    for ip in _lan_ips():
        _log("局域网 http://%s:%s/" % (ip, rt.port))
    server = _DaemonThreadingServer(("0.0.0.0", rt.port), ShareHandler)
    global _SERVER
    with _SERVER_LOCK:
        _SERVER = server
    threading.Thread(target=server.serve_forever, name="ShareHTTPServer", daemon=True).start()
    return server


def stop_server() -> None:
    global _SERVER
    with _SERVER_LOCK:
        srv = _SERVER
        _SERVER = None
    if srv is not None:
        try:
            srv.shutdown()
        except OSError:
            pass
        try:
            srv.server_close()
        except OSError:
            pass
    try:
        _log("服务已停止")
    except RuntimeError:
        pass
