@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在安装打包依赖...
python -m pip install -r requirements-launcher.txt -q
echo 正在打包为单文件 exe（无控制台窗口）...
python -m PyInstaller --noconfirm share_launcher.spec
echo.
echo 完成。exe 路径： dist\share_launcher_v2.exe
echo 可将 exe 拷到任意文件夹；首次运行会在同目录生成 share_config.json 与 share_server.log
echo 若旧版 exe 正在运行无法覆盖，请先关闭托盘里的程序再重新打包。
pause
