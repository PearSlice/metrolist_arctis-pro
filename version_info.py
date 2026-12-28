"""Writes the details that Windows shows in the properties of the .exe, and its version. Used by build.ps1.

The version is the newest one in CHANGELOG.md. A build with unreleased changes says so.
"""

import re
import sys
from pathlib import Path

headings = re.findall(r"^## (\S+)", Path("CHANGELOG.md").read_text(encoding="utf-8"), re.MULTILINE)
version = next(heading for heading in headings if heading[0].isdigit())
numbers = (*map(int, version.split(".")), 0)
if headings[0] != version:
    version += " with unreleased changes"
details = {
    "CompanyName": "PearSlice",
    "FileDescription": "Metrolist on the Arctis Nova Pro base station",
    "FileVersion": version,
    "InternalName": "metrolist_arctis-pro",
    "LegalCopyright": "Copyright (c) 2026 PearSlice. See LICENSE.",
    "OriginalFilename": "metrolist_arctis-pro.exe",
    "ProductName": "metrolist_arctis-pro",
    "ProductVersion": version,
}
Path(sys.argv[2]).write_text(version, encoding="utf-8")
strings = ", ".join(f"StringStruct({name!r}, {value!r})" for name, value in details.items())
Path(sys.argv[1]).write_text(
    f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}),
  kids=[
    StringFileInfo([StringTable('040904B0', [{strings}])]),
    VarFileInfo([VarStruct('Translation', [0x0409, 1200])]),
  ],
)
""",
    encoding="utf-8",
)
