# -*- mode: python ; coding: utf-8 -*-
# python -m PyInstaller --onefile --windowed Lastfm2Foobar.py --icon=E:\YandexDisk\GitHub\lastfm2foobar\Lastfm2Foobar.ico --add-data "Lastfm2Foobar.ico;."
# python -m PyInstaller --noconfirm Lastfm2Foobar.spec
# source .venv/bin/activate


a = Analysis(
    ['Lastfm2Foobar.py'],
    pathex=[],
    binaries=[],
    datas=[('Lastfm2Foobar.ico', '.')],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='Lastfm2Foobar',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['E:/YandexDisk/GitHub/lastfm2foobar/Lastfm2Foobar.ico'],
)
