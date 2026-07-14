# 局域网文件分享 (lan-file-share)

轻量局域网 HTTP 文件分享服务：上传下载、目录浏览、可选托盘启动器与开机自启。

**网页介绍：** https://cuishaoyang.com/lan-file-share  
**本仓库：** https://github.com/Cuishaoyang99/lan-file-share

## 功能

- 本机目录通过 HTTP 在局域网内分享
- 浏览器上传 / 下载 / 打包
- 可选图形启动器（托盘）与 Windows 启动项脚本
- 可打包为独立 exe

## 技术栈

- Python 3（标准库 HTTP 服务）
- Tkinter / pystray（启动器）
- PyInstaller（可选打包）

## 快速开始

```bash
# 仅命令行服务（无额外依赖）
python app.py
# 或
python share_server.py
```

图形启动器：

```bash
pip install -r requirements-launcher.txt
python share_launcher.py
```

## 主要文件

- `app.py` / `share_server.py` — 分享服务
- `share_launcher.py` — 图形启动器
- `index.html` — Web UI
- `shared/` — 默认分享目录

## 免责声明

仅建议在可信局域网内使用。请勿在公网裸奔暴露未鉴权服务。
