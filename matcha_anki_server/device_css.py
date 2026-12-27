"""Prepares a card's CSS and pictures for a small device, so it parses and scales less.

trim_css keeps only the rules that can apply to the card: a selector naming a class or id the
card's HTML does not have is left out (the device's body only has class "card", so Anki's
.nightMode, .mobile and similar rules go too), and so are at-rules the device does not use.
sized_images marks each <img> whose shown width is set in px with "#w<width>" on its src: the
picture is then sent at that width and the device draws it as it is."""
from __future__ import annotations

import re

# CSS px to device px, as the device's layout counts them (cardhtml.rs PX).
PX = 1.46
DROPPED_AT = ("@font-face", "@import", "@keyframes", "@-webkit-keyframes", "@charset", "@page", "@supports")
TOKEN = re.compile(r"([.#])(-?[_a-zA-Z][\w-]*)")
NOT = re.compile(r":not\([^)]*\)")


def _blocks(css: str):
    """(head, body) pairs at the top level; body is None for a statement like @import."""
    i, n = 0, len(css)
    while i < n:
        brace = css.find("{", i)
        semi = css.find(";", i)
        if brace < 0:
            return
        if 0 <= semi < brace and css[i:semi].strip().startswith("@"):
            yield css[i:semi].strip(), None
            i = semi + 1
            continue
        depth, j = 1, brace + 1
        while j < n and depth:
            depth += {"{": 1, "}": -1}.get(css[j], 0)
            j += 1
        yield css[i:brace].strip(), css[brace + 1:j - 1]
        i = j


def _keeps(selector: str, classes: set, ids: set) -> bool:
    for kind, name in TOKEN.findall(NOT.sub("", selector)):
        if (kind == "." and name not in classes) or (kind == "#" and name not in ids):
            return False
    return True


def html_names(html: str) -> tuple[set, set]:
    classes, ids = {"card"}, set()
    # Quoted or not: class="a b", class='a', class=a
    value = r"""\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'>]+))"""
    for m in re.finditer(r"\bclass" + value, html, re.I):
        classes.update((m.group(1) or m.group(2) or m.group(3) or "").split())
    for m in re.finditer(r"\bid" + value, html, re.I):
        ids.add((m.group(1) or m.group(2) or m.group(3) or "").strip())
    return classes, ids


def trim_css(css: str, html: str) -> str:
    classes, ids = html_names(html)
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)

    def walk(text: str) -> str:
        out = []
        for head, body in _blocks(text):
            if body is None or head.lower().startswith(DROPPED_AT):
                continue
            if head.startswith("@"):
                inner = walk(body)
                if inner:
                    out.append(head + "{" + inner + "}")
                continue
            kept = [s.strip() for s in head.split(",") if s.strip() and _keeps(s, classes, ids)]
            body = " ".join(body.split())
            if kept and body:
                out.append(",".join(kept) + "{" + body + "}")
        return "".join(out)

    return walk(css)


def _px(value: str | None) -> float | None:
    m = re.fullmatch(r"\s*([\d.]+)\s*(px)?\s*(!important)?\s*", value or "")
    return float(m.group(1)) if m else None


def _decls(text: str) -> dict:
    out = {}
    for part in text.split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _img_rules(css: str) -> dict:
    """Declarations of rules for every img (selector "img" or "... img")."""
    out = {}
    for head, body in _blocks(re.sub(r"/\*.*?\*/", "", css, flags=re.S)):
        if body is None or head.startswith("@"):
            continue
        if any(s.strip() == "img" or s.strip().endswith(" img") for s in head.split(",")):
            out.update(_decls(body))
    return out


IMG = re.compile(r"<img\b[^>]*>", re.I)
# A name in quotes may have spaces.
SRC = re.compile(r"""\bsrc\s*=\s*(?:"(?P<a>[^"]*)"|'(?P<b>[^']*)'|(?P<c>[^"'\s>]+))""", re.I)
ATTR = re.compile(r"""\b([\w-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")


def shown_width(tag: str, css_img: dict, size: tuple[int, int] | None) -> int | None:
    """The width in device px a picture is drawn at, when CSS px fix it; None when not known."""
    attrs = {m.group(1).lower(): m.group(2) or m.group(3) or m.group(4) or "" for m in ATTR.finditer(tag)}
    style = {**css_img, **_decls(attrs.get("style", ""))}
    want_w = _px(style.get("width")) or _px(attrs.get("width"))
    want_h = _px(style.get("height")) or _px(attrs.get("height"))
    max_w = _px(style.get("max-width"))
    # The device's own sums (cardhtml.rs, "img"): whole device px, then the aspect.
    w = None
    if want_w:
        w = int(want_w * PX)
    elif want_h and size and size[1]:
        w = size[0] * int(want_h * PX) // size[1]
    if max_w:
        w = min(w if w is not None else (size[0] if size else int(max_w * PX)), int(max_w * PX))
    return None if w is None else max(1, w)


def image_names(html: str) -> list[str]:
    """The src of each <img>, as written: entities stay, since the device names its files by it."""
    found = (SRC.search(tag) for tag in IMG.findall(html))
    return [m[m.lastgroup] for m in found if m and m[m.lastgroup]]


def sized_images(html: str, css: str, size_of) -> str:
    """Adds "#w<width>" to the src of each <img> drawn narrower than its picture."""
    css_img = _img_rules(css)

    def one(m):
        tag = m.group(0)
        src = SRC.search(tag)
        if not src or not src[src.lastgroup] or "#" in src[src.lastgroup]:
            return tag
        size = size_of(src[src.lastgroup])
        w = shown_width(tag, css_img, size)
        if w is None or (size and w >= size[0]):
            return tag
        end = src.end(src.lastgroup)
        return tag[:end] + f"#w{w}" + tag[end:]

    return IMG.sub(one, html)


def split_width(name: str) -> tuple[str, int | None]:
    """"a.png#w120" -> ("a.png", 120)."""
    m = re.fullmatch(r"(.*)#w(\d+)", name)
    return (m.group(1), int(m.group(2))) if m else (name, None)
