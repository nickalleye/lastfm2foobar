# PyInstaller injects Analysis/PYZ/EXE when it executes this spec,
# so static analyzers cannot see them.
# pyright: reportUndefinedVariable=false, reportUnknownVariableType=false, reportUnknownMemberType=false
# ---------------------------------------------------------------------------
# Build cheat sheet (run from the project root)
# ---------------------------------------------------------------------------
#   pip install pyinstaller
#   pyinstaller --noconfirm Converter.spec
#
# Output: dist/converter(.exe) - console build of the bare converter
# (logic/converter.py). Useful for running conversion without the GUI.
# ---------------------------------------------------------------------------

a = Analysis(
    ['logic/converter.py'],
    pathex=[],
    binaries=[],
    datas=[],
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
    name='converter',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
