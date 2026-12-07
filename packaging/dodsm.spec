# PyInstaller build: `uv run pyinstaller packaging/dodsm.spec --noconfirm`
# Output: packaging/dist/dodsm/  (dodsm.exe = the app window, dodsmc.exe = the same with a console
# for command-line use). One folder, not one file: it starts faster and is flagged by antivirus less.
from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH).parent
src = root / "src" / "dodsm"

datas = [
    (str(src / "web"), "dodsm/web"),
    (str(src / "data"), "dodsm/data"),
]
binaries = []
hiddenimports = [
    "tkinter", "tkinter.filedialog", "tkinter.commondialog", "tkinter.dialog",
    "keyring.backends.Windows", "win32ctypes.pywin32.pywintypes",
    "uvicorn.logging", "uvicorn.loops.auto", "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto", "uvicorn.lifespan.on", "infi.systray",
]  # fmt: skip
for pkg in ("webview", "clr_loader", "pythonnet"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h

a = Analysis(
    [str(root / "packaging" / "entry.py")],
    pathex=[str(root / "src")],
    datas=datas,
    binaries=binaries,
    hiddenimports=hiddenimports,
    excludes=["pytest", "ruff", "pip_licenses", "PyInstaller"],
)
pyz = PYZ(a.pure)
icon = str(src / "web" / "static" / "dodsm.ico")
app_exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="dodsm", console=False, icon=icon)
cli_exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="dodsmc", console=True, icon=icon)
coll = COLLECT(app_exe, cli_exe, a.binaries, a.datas, name="dodsm")
