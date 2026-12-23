# PyInstaller one-directory build. Run packaging/build.ps1 rather than this file directly.
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

from remindme import __version__

ROOT = Path(SPECPATH).parent
numbers = tuple(int(n) for n in __version__.split(".")) + (0,)
version = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
    kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("CompanyName", "Debcode2006"),
            StringStruct("FileDescription", "RemindMe"),
            StringStruct("FileVersion", __version__),
            StringStruct("LegalCopyright", "MIT License"),
            StringStruct("OriginalFilename", "RemindMe.exe"),
            StringStruct("ProductName", "RemindMe"),
            StringStruct("ProductVersion", __version__),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x409, 1200])]),
    ],
)

a = Analysis(
    [str(ROOT / "src/remindme/__main__.py")],
    pathex=[str(ROOT / "src")],
    datas=[
        (str(ROOT / "LICENSE"), "licenses"),
        (str(ROOT / "THIRD_PARTY_NOTICES.md"), "licenses"),
        (str(ROOT / "packaging/licenses"), "licenses"),
    ],
    excludes=["tkinter", "unittest", "pydoc", "PySide6.QtOpenGL", "PySide6.QtQml", "PySide6.QtQuick",
              "ssl", "_ssl", "_hashlib", "bz2", "_bz2", "lzma", "_lzma", "decimal", "_decimal",
              "unicodedata"],
)
# Files a plain widgets application never loads. The icons are drawn in code, so no image format
# plugins are needed, and Windows 10 and later provide the C runtime (ucrtbase, api-ms-win-*).
UNUSED = ("opengl32sw", "qt6pdf", "qt6qml", "qt6quick", "qt6opengl", "qt6virtualkeyboard",
          "/translations/", "/tls/", "/networkinformation/", "libcrypto", "libssl",
          "/imageformats/", "/iconengines/", "qt6svg", "/generic/", "qdirect2d", "qoffscreen",
          "qminimal", "ucrtbase", "/api-ms-win-")
def keep(entry):
    name = "/" + entry[0].replace("\\", "/").lower()
    return not any(part in name for part in UNUSED)
a.binaries = [b for b in a.binaries if keep(b)]
a.datas = [d for d in a.datas if keep(d)]

exe = EXE(
    PYZ(a.pure), a.scripts, exclude_binaries=True, name="RemindMe", console=False, upx=False,
    icon=str(ROOT / "build/remindme.ico"), version=version,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="RemindMe")
