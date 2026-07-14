# PyInstaller 瑙勬牸锛氬崟鏂囦欢銆佹棤鎺у埗鍙般€佸唴缃?index.html
# 鐢ㄦ硶锛?build_exe.bat 鎴? pyinstaller share_launcher.spec

block_cipher = None

a = Analysis(
    ["share_launcher.py"],
    pathex=[],
    binaries=[],
    datas=[("index.html", ".")],
    hiddenimports=["share_server", "PIL.Image", "pystray._win32"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="share_launcher_v2",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

