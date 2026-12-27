"""The card design of the "Matcha sentence" note type, for words saved while reading.

front.html, back.html and style.css are the same files as in the Flashcards app
(plugins/flashcards/anki in dessen-matcha-plugins), which sends them when it creates the note type.
Flashcards 0.1 sent the template without any styling; restyle gives such a note type the design."""
from __future__ import annotations

import pathlib

from anki.collection import Collection

NOTE_TYPE = "Matcha sentence"
PLAIN_FRONT = '<div class="sentence">{{Sentence}}</div>\n<div class="book">{{Book}}</div>'
PLAIN_BACK = """<div class="word">{{#Furigana}}{{furigana:Furigana}}{{/Furigana}}{{^Furigana}}{{Word}}{{/Furigana}}</div>
<div class="reading">{{Reading}}</div>
<hr>
<div class="def">{{Definition}}</div>
<hr>
<div class="sentence small">{{Sentence}}</div>
<div class="book">{{Book}}</div>"""


def _file(name: str) -> str:
    return (pathlib.Path(__file__).parent / name).read_text(encoding="utf-8")


def restyle(col: Collection) -> bool:
    """Puts the design on a note type still as Flashcards 0.1 made it. One with any styling or a
    changed template is somebody's own and stays. True when it changed something."""
    model = col.models.by_name(NOTE_TYPE)
    if model is None or len(model["tmpls"]) != 1 or model["css"].strip():
        return False
    card = model["tmpls"][0]
    if (card["qfmt"].strip(), card["afmt"].strip()) != (PLAIN_FRONT, PLAIN_BACK):
        return False
    card["qfmt"], card["afmt"], model["css"] = _file("front.html"), _file("back.html"), _file("style.css")
    col.models.update_dict(model)
    return True
