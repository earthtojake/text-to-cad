"""cad's loader of the native library and the page's modules (cad's ``cad/_libcad/*.py``) put beside what the libcad
wheel installed, in the Python that runs this, with an empty ``cad`` package around it: what CI's checks of the wheel
read it with, as cad reads it once both are installed (the wheel carries its built files alone).

    python tools/loader.py     # by the Python the wheel is installed in
"""
from __future__ import annotations

import shutil
import sysconfig
from pathlib import Path

LOADER = Path(__file__).resolve().parents[2] / "cad" / "src" / "cad" / "_libcad"


def main() -> None:
    for scheme in ("platlib", "purelib"):
        folder = Path(sysconfig.get_paths()[scheme]) / "cad" / "_libcad"
        if folder.is_dir():
            break
    else:
        raise SystemExit("loader.py: no libcad wheel is installed here (no cad/_libcad/ in site-packages)")
    for module in sorted(LOADER.glob("*.py")):
        shutil.copyfile(module, folder / module.name)
    (folder.parent / "__init__.py").touch()
    print(f"cad's loader at {folder}")


if __name__ == "__main__":
    main()
