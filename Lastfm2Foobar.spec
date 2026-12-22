# PyInstaller injects Analysis/PYZ/EXE when it executes this spec,
# so static analyzers cannot see them.
# pyright: reportUndefinedVariable=false, reportUnknownVariableType=false, reportUnknownMemberType=false
# ---------------------------------------------------------------------------
# Build cheat sheet (run from the project root)
# ---------------------------------------------------------------------------
# Setup (once):
#   python -m venv .venv
#   .venv\Scripts\activate            (Windows)
#   source .venv/bin/activate         (Linux)
#   pip install pyinstaller
#
# Build the foobar2000 app (windowed, single exe):
#   pyinstaller --noconfirm Lastfm2Foobar.spec
#
# Build the Strawberry app (same layout, different entry script):
#   pyinstaller --noconfirm --onefile --windowed Lastfm2Foobar.py
#   (or copy this spec and change Analysis(['Lastfm2Strawberry.py']))
#
# Build the bare converter (console, no GUI):
#   pyinstaller --noconfirm Converter.spec
#
# Output goes to dist/Lastfm2Foobar.exe (or dist/converter).
# The spec bundles logic/ automatically (it is a package);
# icons are taken from assets/.
# ---------------------------------------------------------------------------

a = Analysis(
    ['Lastfm2Foobar.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('assets/Lastfm2Foobar.ico', 'assets'),
    ],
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
    icon=['assets/Lastfm2Foobar.ico'],
)
