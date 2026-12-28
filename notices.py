"""Writes the licenses of everything inside the .exe to the given file. Used by build.ps1."""

import sys
from importlib.metadata import distribution
from pathlib import Path

texts = [("Python", next(Path(sys.base_prefix).glob("LICENSE*")).read_text(encoding="utf-8"))]
for name in ("hidapi", "pillow", "pyinstaller"):
    files = [file for file in distribution(name).files if "dist-info" in str(file)]
    found = [file for file in files if file.name.upper().startswith(("LICEN", "COPYING"))]
    # hidapi may be used under any one of its licenses. This project uses the BSD one.
    if name == "hidapi":
        found = [file for file in found if file.name == "LICENSE-bsd.txt"]
    if not found:
        sys.exit(f"No license found for {name}")
    texts += [(name, file.locate().read_text(encoding="utf-8")) for file in found]
line = "=" * 78
Path(sys.argv[1]).write_text("\n\n".join(f"{line}\n{name}\n{line}\n\n{text.strip()}" for name, text in texts) + "\n", encoding="utf-8")
