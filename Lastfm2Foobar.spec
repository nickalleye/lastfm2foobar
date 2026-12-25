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
# The foobar build also creates dist/Lastfm2Foobar-v<version>.zip
# (exe + readme.txt), with the version read from Lastfm2Foobar.py.
# The spec bundles logic/ automatically (it is a package);
# icons are taken from assets/.
# ---------------------------------------------------------------------------

import re
import zipfile
from pathlib import Path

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


# ---------------------------------------------------------------------------
# Release archive: dist/Lastfm2Foobar-v<version>.zip (exe + readme.txt)
# ---------------------------------------------------------------------------
def _app_version(script_path):
    match = re.search(
        r'^APP_VERSION\s*=\s*["\']([^"\']+)["\']',
        Path(script_path).read_text(encoding='utf-8'),
        re.MULTILINE,
    )
    if not match:
        raise SystemExit('APP_VERSION not found in ' + script_path)
    return match.group(1)


_version = _app_version('Lastfm2Foobar.py')
_dist = Path('dist')
_zip_path = _dist / f'Lastfm2Foobar-v{_version}.zip'
with zipfile.ZipFile(_zip_path, 'w', zipfile.ZIP_DEFLATED) as _zip:
    _zip.write(_dist / 'Lastfm2Foobar.exe', 'Lastfm2Foobar.exe')
    _zip.write('readme.txt', 'readme.txt')
print('Created', _zip_path)
