"""Collect third-party runtime notices from the same installations used to build CamQuay."""

import argparse
import json
import platform
import pyexpat
import sqlite3
import ssl
import sys
import zlib
from importlib.metadata import distribution
from pathlib import Path


MODULES = Path(__file__).resolve().parents[1] / "frontend" / "node_modules"
PYTHON_PACKAGES = {
    "openpyxl": ["LICENCE.rst"],
    "et-xmlfile": ["LICENCE.rst", "LICENCE.python"],
    "defusedxml": ["LICENSE"],
    "PyInstaller": ["COPYING.txt"],
}
VUE_PACKAGES = ["vue", "@vue/runtime-dom", "@vue/runtime-core", "@vue/shared", "@vue/reactivity"]


def collect():
    # The Windows interpreter ships an aggregate license including Microsoft
    # redistributable terms, bzip2, libffi, and Apache 2.0 for OpenSSL 3.
    notices = {"Python.txt": (Path(sys.base_prefix) / "LICENSE.txt").read_text(encoding="utf-8")}
    index = [
        "CamQuay | Third-party notices for the Windows distribution",
        "",
        f"CPython {platform.python_version()} (bundled without source changes) - Python.txt",
        f"{ssl.OPENSSL_VERSION} - see Apache License 2.0 in Python.txt",
        f"SQLite {sqlite3.sqlite_version} - public domain, https://sqlite.org/copyright.html",
        f"zlib {zlib.ZLIB_RUNTIME_VERSION} - Jean-loup Gailly and Mark Adler, https://zlib.net/zlib_license.html",
        f"{pyexpat.EXPAT_VERSION} - Expat.txt",
        "",
    ]
    for name, licenses in PYTHON_PACKAGES.items():
        package = distribution(name)
        texts = []
        for file in licenses:
            content = package.read_text(file)
            if not content or not content.strip():
                raise ValueError(f"Missing license for {name} ({file})")
            texts.append(content)
        if name == "PyInstaller" and "Bootloader Exception" not in texts[0]:
            raise ValueError("PyInstaller bootloader exception missing")
        notices[f"{name}.txt"] = "\n\n".join(texts)
        index.append(f"{name} {package.version} - {name}.txt")

    index.extend(["", "Vue runtime, icons and Vite preload helper"])
    for name in [*VUE_PACKAGES, "lucide-vue-next", "vite"]:
        root = MODULES / name
        package = json.loads((root / "package.json").read_text(encoding="utf-8"))
        if name == "vite":
            # Vite's bundled build-time dependencies are not in the desktop app.
            text = (root / "LICENSE.md").read_text(encoding="utf-8")
            text = text.partition("# Licenses of bundled dependencies")[0]
        else:
            text = (root / "LICENSE").read_text(encoding="utf-8")
        filename = name.replace("@", "").replace("/", "-") + ".txt"
        notices[filename] = text
        index.append(f"{name} {package['version']} - {filename}")

    # Both attribution blocks use the standard MIT grant, also shipped by Vue.
    grant = notices["vue.txt"]
    grant = grant[grant.index("Permission is hereby granted"):]
    notices["Expat.txt"] = (
        "Copyright (c) 1998-2000 Thai Open Source Software Center Ltd and Clark Cooper\n"
        "Copyright (c) 2001-2025 Expat maintainers\n\n" + grant
    )
    notices["lucide-vue-next.txt"] += (
        "\nFeather portions (MIT)\nCopyright (c) 2013-2022 Cole Bemis\n\n" + grant
    )
    notices["INDEX.txt"] = "\n".join(index) + "\n"
    return notices


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app_dir", type=Path)
    args = parser.parse_args()
    notices = collect()
    output = args.app_dir / "licenses"
    output.mkdir(parents=True, exist_ok=True)
    for name, text in notices.items():
        if not text.strip():
            raise ValueError(f"Empty notice file: {name}")
        (output / name).write_text(text, encoding="utf-8", newline="\n")
    print(f"Collected {len(notices)} third-party notice files.")


if __name__ == "__main__":
    main()
