"""
图形启动器：配置共享目录与端口；关闭窗口后保留托盘与后台 HTTP 服务。
打包为 exe 时与 index.html 一并由 PyInstaller 内置。
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import webbrowser
from pathlib import Path
from tkinter import Button, Entry, Frame, Label, Spinbox, StringVar, Tk, filedialog, messagebox

try:
    from PIL import Image
    import pystray
    from pystray import Menu, MenuItem
except ImportError:
    Image = None  # type: ignore
    pystray = None  # type: ignore
    Menu = None  # type: ignore
    MenuItem = None  # type: ignore


def bundle_dir() -> Path:
    """exe 旁或脚本旁，用于配置与日志。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def resource_dir() -> Path:
    """内置资源（index.html）。"""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent


CONFIG_NAME = "share_config.json"
_tray_icon = None
_root: Tk | None = None
_server_started = False


def config_path() -> Path:
    return bundle_dir() / CONFIG_NAME


def load_config() -> dict:
    default_share = bundle_dir() / "shared"
    p = config_path()
    if p.is_file():
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            share = str(data.get("share_dir") or default_share)
            port = int(data.get("port") or 8055)
            return {"share_dir": share, "port": port}
        except (OSError, ValueError, TypeError):
            pass
    return {"share_dir": str(default_share), "port": 8055}


def save_config(cfg: dict) -> None:
    p = config_path()
    p.write_text(
        json.dumps({"share_dir": cfg["share_dir"], "port": int(cfg["port"])}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def build_runtime_from_ui(share_str: str, port: int):
    from share_server import Runtime

    return Runtime(
        app_dir=resource_dir(),
        shared_dir=Path(share_str).expanduser().resolve(),
        port=int(port),
        max_upload_mb=int(os.environ.get("MAX_UPLOAD_MB", "500")),
        log_path=(bundle_dir() / "share_server.log").resolve(),
    )


def start_service(share_str: str, port: int, show_err: bool = True) -> bool:
    from share_server import start_server_background, stop_server

    global _server_started
    stop_server()
    try:
        rt = build_runtime_from_ui(share_str, port)
        start_server_background(rt)
        _server_started = True
        return True
    except OSError as e:
        if show_err:
            messagebox.showerror("启动失败", "无法绑定端口或服务异常：\n%s" % e)
        return False


def open_share_folder(path: str) -> None:
    p = Path(path).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.startfile(str(p))  # type: ignore[attr-defined]
    except OSError as e:
        messagebox.showerror("打开失败", str(e))


def open_browser(port: int) -> None:
    webbrowser.open("http://127.0.0.1:%s/" % port)


def lan_ipv4_list() -> list[str]:
    ips: list[str] = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            ip = info[4][0]
            if ":" in ip or ip.startswith("127."):
                continue
            if ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def _tray_image():
    if Image is None:
        return None
    img = Image.new("RGB", (64, 64), (79, 140, 255))
    return img


def show_window() -> None:
    if _root is not None:
        _root.deiconify()
        _root.lift()
        _root.attributes("-topmost", True)
        _root.after(200, lambda: _root.attributes("-topmost", False))


def hide_to_tray() -> None:
    if _root is None:
        return
    if pystray is None:
        if not messagebox.askokcancel(
            "最小化",
            "未安装 pystray / Pillow 时无法使用托盘。\n点「确定」将隐藏窗口（服务仍在运行），可从任务栏恢复。",
        ):
            return
    _root.withdraw()


def quit_app(icon=None) -> None:
    from share_server import stop_server

    stop_server()
    if icon is not None:
        try:
            icon.stop()
        except Exception:
            pass
    if _root is not None:
        _root.after(0, _root.quit)
        try:
            _root.destroy()
        except Exception:
            pass
    os._exit(0)


def setup_tray(get_share_fn, get_port_fn) -> None:
    global _tray_icon
    if pystray is None or Image is None:
        return

    def on_show(icon, item):
        _root.after(0, show_window)

    def on_folder(icon, item):
        p = get_share_fn()
        _root.after(0, lambda: open_share_folder(p))

    def on_browser(icon, item):
        po = int(get_port_fn())
        _root.after(0, lambda: open_browser(po))

    def on_quit(icon, item):
        quit_app(icon)

    image = _tray_image()
    if image is None:
        return
    menu = Menu(
        MenuItem("显示主窗口", on_show),
        MenuItem("打开共享文件夹", on_folder),
        MenuItem("在浏览器打开", on_browser),
        MenuItem("退出并停止服务", on_quit),
    )
    _tray_icon = pystray.Icon("lan_file_share", image, "局域网文件分享", menu)
    threading.Thread(target=_tray_icon.run, daemon=True).start()


def main() -> None:
    global _root
    cfg = load_config()

    root = Tk()
    _root = root
    root.title("局域网文件分享")
    root.minsize(460, 360)

    var_share = StringVar(value=cfg["share_dir"])
    var_port = StringVar(value=str(cfg["port"]))

    f = Frame(root, padx=14, pady=12)
    f.pack(fill="both", expand=True)

    Label(f, text="共享文件夹路径（文件保存与此）").pack(anchor="w")
    row1 = Frame(f)
    row1.pack(fill="x", pady=(0, 8))
    ent = Entry(row1, textvariable=var_share)
    ent.pack(side="left", fill="x", expand=True, padx=(0, 8))

    def browse():
        d = filedialog.askdirectory(initialdir=var_share.get() or bundle_dir())
        if d:
            var_share.set(d)

    Button(row1, text="浏览…", command=browse).pack(side="right")

    Label(f, text="HTTP 端口").pack(anchor="w")
    sp = Spinbox(f, from_=1024, to=65535, textvariable=var_port, width=10)
    sp.pack(anchor="w", pady=(0, 10))

    status = Label(f, text="", fg="#555", wraplength=440, justify="left")
    status.pack(anchor="w", pady=6)
    Label(f, text="可访问链接（点击可打开，右侧可复制）").pack(anchor="w", pady=(4, 0))
    links_box = Frame(f)
    links_box.pack(fill="x", pady=(2, 6))

    def refresh_status():
        p = int(var_port.get() or 8055)
        status.config(
            text="共享目录：%s\n关闭窗口后服务仍在后台（见托盘图标）。" % (var_share.get(),)
        )
        for w in links_box.winfo_children():
            w.destroy()
        links = ["http://127.0.0.1:%s/" % p] + ["http://%s:%s/" % (ip, p) for ip in lan_ipv4_list()]
        seen: set[str] = set()
        for link in links:
            if link in seen:
                continue
            seen.add(link)
            row = Frame(links_box)
            row.pack(fill="x", pady=1)
            lb = Label(row, text=link, fg="#1f6feb", cursor="hand2", anchor="w", justify="left")
            lb.pack(side="left", fill="x", expand=True)
            lb.bind("<Button-1>", lambda _e, u=link: webbrowser.open(u))
            Button(row, text="复制", command=lambda u=link: (root.clipboard_clear(), root.clipboard_append(u))).pack(
                side="right"
            )

    def apply_and_restart():
        try:
            port = int(var_port.get())
        except ValueError:
            messagebox.showerror("错误", "端口必须是数字")
            return
        share = var_share.get().strip()
        if not share:
            messagebox.showerror("错误", "请填写共享文件夹路径")
            return
        save_config({"share_dir": share, "port": port})
        if start_service(share, port):
            refresh_status()
            messagebox.showinfo("已应用", "设置已保存，服务已按新配置运行。")
        else:
            refresh_status()

    bf = Frame(f)
    bf.pack(fill="x", pady=10)
    Button(bf, text="保存并重启服务", command=apply_and_restart).pack(side="left", padx=(0, 8))
    Button(
        bf,
        text="打开共享文件夹",
        command=lambda: open_share_folder(var_share.get()),
    ).pack(side="left", padx=(0, 8))
    Button(
        bf,
        text="浏览器打开",
        command=lambda: open_browser(int(var_port.get() or 8055)),
    ).pack(side="left")

    root.protocol("WM_DELETE_WINDOW", hide_to_tray)

    def fit_window_to_content() -> None:
        """根据控件内容与屏幕大小智能设置初始窗口尺寸并居中，避免首开被遮挡。"""
        root.update_idletasks()
        req_w = max(520, root.winfo_reqwidth() + 24)
        req_h = max(460, root.winfo_reqheight() + 24)
        sw = root.winfo_screenwidth()
        sh = root.winfo_screenheight()
        width = min(req_w, max(420, sw - 80))
        height = min(req_h, max(360, sh - 120))
        x = max((sw - width) // 2, 0)
        y = max((sh - height) // 2 - 24, 0)
        root.geometry(f"{width}x{height}+{x}+{y}")

    def get_share():
        return var_share.get().strip() or str(bundle_dir() / "shared")

    def get_port():
        try:
            return int(var_port.get())
        except ValueError:
            return 8055

    setup_tray(get_share, get_port)

    if start_service(get_share(), get_port(), show_err=True):
        refresh_status()
    else:
        refresh_status()

    fit_window_to_content()
    root.mainloop()


if __name__ == "__main__":
    main()
