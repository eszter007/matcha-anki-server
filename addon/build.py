#!/usr/bin/env python3
"""Builds the Anki add-on: python3 addon/build.py [output folder]. The add-on carries the server's
own card code, copied in here."""
import os
import sys
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
NAME = "flashcards_plugin_sync"
SERVER = os.path.join(os.path.dirname(HERE), "matcha_anki_server")
SHARED = ("__init__.py", "api.py", "ankiweb.py", "device_css.py", "device_html.py", "mined_card")


def files():
    """(path in the add-on, path on disk)."""
    own = os.path.join(HERE, NAME)
    for name in sorted(os.listdir(own)):
        if name.endswith((".py", ".json")) and name != "meta.json":
            yield name, os.path.join(own, name)
    yield "LICENSE", os.path.join(os.path.dirname(HERE), "LICENSE")
    for name in SHARED:
        path = os.path.join(SERVER, name)
        for file in sorted(os.listdir(path)) if os.path.isdir(path) else [""]:
            full = os.path.join(path, file) if file else path
            if os.path.isfile(full):
                yield "/".join(p for p in ("matcha_anki_server", name, file) if p), full


def build(out: str) -> str:
    os.makedirs(out, exist_ok=True)
    target = os.path.join(out, NAME + ".ankiaddon")
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
        for name, path in files():
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))  # the same bytes for the same files
            info.compress_type = zipfile.ZIP_DEFLATED
            with open(path, "rb") as f:
                z.writestr(info, f.read())
    return target


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "dist")))
