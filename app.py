"""
命令行启动：无 GUI。需要图形托盘与配置请运行 share_launcher.py 或打包后的 exe。
"""
from __future__ import annotations

import os
from pathlib import Path

from share_server import Runtime, serve_forever_console


def main() -> None:
    app_dir = Path(__file__).resolve().parent
    rt = Runtime(
        app_dir=app_dir,
        shared_dir=Path(os.environ.get("SHARE_DIR", app_dir / "shared")).resolve(),
        port=int(os.environ.get("PORT", "8055")),
        max_upload_mb=int(os.environ.get("MAX_UPLOAD_MB", "500")),
        log_path=Path(os.environ.get("SHARE_SERVER_LOG", app_dir / "share_server.log")).resolve(),
    )
    serve_forever_console(rt)


if __name__ == "__main__":
    main()
