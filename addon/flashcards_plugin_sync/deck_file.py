"""Deck files for the Flashcards plugin, and its review files, without a server.

/flashcards/<deck>.deck is written here (or by the tools page) and read by the plugin:

  "FCD1", then sections: u8 kind, u32 length, data. All numbers are little endian.
    1  JSON: {"id", "name", "created" (ms), "source" ("anki" or "apkg"), "taken" (ms: the newest
       review of the plugin that this file already counts), "cards", "settings" (deckPresets.get)}
    3  the cards in order: u64 card, u64 note, u8 0
    4  progress of studied cards, sorted by card: u64 card, f32 stability, f32 difficulty, u16 due,
       u16 last review, u16 repetitions, u8 lapses, u8 0; days count from 2020-01-01 in local time
    5  JSON: {CSS file: CSS}
    2  card sides, a chunk as device.pack sends it
    7  JSON: [{"id", "fields"}]: Matcha sentence notes, which the plugin lays out itself
    6  a picture: u16 length and UTF-8 name, u16 width, u16 height, bits (as device.picture)
    0  the end: a file without it was cut short

/flashcards/<deck>.reviews is written by the plugin:

  "FCR1", u64 deck, u32 reviews, u32 cards, u32 leeches, then
    reviews  u64 card, i64 ms, u16 interval, u16 previous interval, u8 rating, u8 kind (0x80: the
             interval is in minutes), u16 seconds
    cards    the reviewed cards' progress, as in section 4
    leeches  u64 card, u64 note
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import struct
import time
from typing import Callable, NamedTuple

DECK_MAGIC = b"FCD1"
REVIEWS_MAGIC = b"FCR1"
FOLDER = "flashcards"
EPOCH = dt.date(2020, 1, 1).toordinal()
MINUTES = 0x80
STATE = struct.Struct("<QffHHHBB")
REVIEW = struct.Struct("<QqHHBBH")
PACK_IDS = 200


class State(NamedTuple):
    card: int
    stability: float
    difficulty: float
    due: int
    last_review: int
    reps: int
    lapses: int
    flags: int


class Review(NamedTuple):
    card: int
    ms: int
    interval: int
    previous: int
    rating: int
    kind: int
    seconds: int


class Reviews(NamedTuple):
    deck: int
    reviews: list
    states: list
    leeches: list

    @property
    def newest(self) -> int:
        return max((r.ms for r in self.reviews), default=0)


def day_of(seconds: float) -> int:
    """The local day of a time, counted from 2020-01-01."""
    return dt.date.fromtimestamp(seconds).toordinal() - EPOCH


def file_stem(name: str) -> str:
    """A deck's name as a file name every SD card takes."""
    stem = re.sub(r'[\x00-\x1f<>:"/\\|?*]+', " ", name.replace("::", " - "))
    stem = " ".join(stem.split()).lstrip(".")
    while len(stem.encode("utf-8")) > 100:
        stem = stem[:-1]
    return stem.rstrip(". ") or "deck"


def sections(data: bytes):
    """(kind, bytes) of each section of a deck file or a device.pack reply."""
    at = len(DECK_MAGIC) if data[:4] == DECK_MAGIC else 0
    while at + 5 <= len(data):
        kind, size = struct.unpack_from("<BI", data, at)
        yield kind, data[at + 5:at + 5 + size]
        at += 5 + size


def read_header(path: str) -> dict | None:
    """The first section of a deck file; None when it is not one."""
    try:
        with open(path, "rb") as f:
            start = f.read(9)
            if start[:4] != DECK_MAGIC or start[4] != 1:
                return None
            return json.loads(f.read(struct.unpack_from("<I", start, 5)[0]))
    except (OSError, ValueError, IndexError, struct.error):
        return None


def parse_reviews(data: bytes) -> Reviews:
    if data[:4] != REVIEWS_MAGIC:
        raise ValueError("not a review file of the Flashcards plugin")
    try:
        deck, n_reviews, n_states, n_leeches = struct.unpack_from("<QIII", data, 4)
        at = 24
        reviews = [Review(*REVIEW.unpack_from(data, at + i * REVIEW.size)) for i in range(n_reviews)]
        at += n_reviews * REVIEW.size
        states = [State(*STATE.unpack_from(data, at + i * STATE.size)) for i in range(n_states)]
        at += n_states * STATE.size
        leeches = [struct.unpack_from("<QQ", data, at + i * 16) for i in range(n_leeches)]
    except struct.error:
        raise ValueError("the review file is not complete") from None
    return Reviews(deck, reviews, states, leeches)


# ---------------------------------------------------------------- the plugin's reviews into Anki

def apply_reviews(api, got: Reviews) -> int:
    """Adds the reviews Anki does not have yet and sets the reviewed cards' schedule; the number
    added. Reading the same file again adds nothing."""
    from .matcha_anki_server.api import RATINGS

    col = api.col
    rows = []
    used: set[int] = set()
    touched: dict[int, int] = {}
    for r in sorted(got.reviews, key=lambda r: r.ms):
        if not 1 <= r.rating <= 4 or not col.db.scalar("select 1 from cards where id = ?", r.card):
            continue
        ms = r.ms
        known = False
        # A review's id is its time. Another card's review at the same ms moves this one on by one.
        while not known:
            other = col.db.first("select cid, ease from revlog where id = ?", ms)
            if other is None and ms not in used:
                break
            known = other is not None and tuple(other) == (r.card, r.rating)
            ms += not known
        if known:
            # Setting a schedule leaves an entry after the review. None: that sync was interrupted.
            if not col.db.scalar("select 1 from revlog where cid = ? and id > ?", r.card, ms):
                touched[r.card] = ms
            continue
        used.add(ms)
        touched[r.card] = ms
        minutes = r.kind & MINUTES
        rows.append({
            "id": str(ms), "cardId": str(r.card), "rating": RATINGS[r.rating - 1],
            "interval": {"value": r.interval * 60, "unit": "seconds"} if minutes else {"value": r.interval, "unit": "days"},
            "previousInterval": {"value": r.previous, "unit": "days"}, "elapsedMs": r.seconds * 1000,
            "kind": {0: "learning", 2: "relearning"}.get(r.kind & ~MINUTES, "review"),
        })
    # A card reviewed in Anki after the plugin keeps the schedule Anki gave it.
    newer = {card for card, ms in touched.items()
             if col.db.scalar("select 1 from revlog where cid = ? and id > ? and ease > 0", card, ms)}
    if rows:
        op = api.reviews_import({"reviews": rows})
        done = api.operations_get(op)
        if done["state"] != "succeeded":
            raise RuntimeError(done["error"]["message"])
    today = day_of(time.time())
    fsrs = bool(col.get_config("fsrs", False))
    for s in got.states:
        if s.card not in touched or s.card in newer:
            continue
        api.set_due_date({"cardIds": [s.card], "days": str(max(s.due - today, 0))})
        patch = {"intervalDays": max(s.due - s.last_review, 1), "repetitions": max(s.reps, 1), "lapses": s.lapses}
        if fsrs:
            patch["fsrsMemory"] = {"stabilityDays": s.stability, "difficulty": min(max(s.difficulty, 1.0), 10.0)}
        api.cards_update({"cardId": s.card, "patch": patch})
    leeches = [(card, note) for card, note in got.leeches if card in touched]
    if leeches:
        api.tags_add({"noteIds": [note for _, note in leeches], "tags": ["leech"]})
        for card, _ in leeches:
            deck = col.get_card(card).current_deck_id()
            conf = col.decks.config_dict_for_deck_id(deck)
            if conf["lapse"].get("leechAction", 0) == 0:
                api.cards_set_suspended({"ids": [card], "suspended": True})
    return len(rows)


# ---------------------------------------------------------------- a deck for the plugin

def card_states(col, ids: list[int]) -> list[State]:
    """The progress of the studied cards among ids, sorted by card."""
    today = day_of(time.time())
    anki_today = col.sched.today
    out = []
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        marks = ",".join("?" * len(part))
        last = dict(col.db.all(f"select cid, max(id) from revlog where ease > 0 and cid in ({marks}) group by cid", *part))
        for card, kind, due, odue, odid, ivl, reps, lapses, data in col.db.all(
                f"select id, type, due, odue, odid, ivl, reps, lapses, data from cards where type != 0 and id in ({marks})", *part):
            due = odue if odid and odue else due
            # Between learning steps Anki keeps a time, not a day.
            day = today if kind == 1 or due > 1_000_000 else today + due - anki_today
            day = min(max(day, 0), 0xFFFF)
            seen = day_of(last[card] / 1000) if card in last else day - ivl
            try:
                memory = json.loads(data or "{}")
            except ValueError:
                memory = {}
            out.append(State(card, float(memory.get("s") or max(ivl, 1)), min(max(float(memory.get("d") or 5), 1.0), 10.0), day,
                             min(max(seen, 0), today), min(max(reps, 1), 0xFFFF), min(lapses, 255), 0))
    return sorted(out)


def write_deck(api, deck_id: int, path: str, taken: int = 0, progress: Callable[[int, int], None] | None = None) -> int:
    """Writes a deck (its subdecks included, suspended cards left out) to path; its number of cards."""
    col = api.col
    deck = col.decks.get(deck_id)
    query = 'deck:"{}" -is:suspended'.format(re.sub(r'([\\"*_])', r"\\\1", deck["name"]))
    ids = list(col.find_cards(query, order="c.due, c.ord, c.id"))  # new cards by their position
    notes = {}
    for start in range(0, len(ids), 500):
        part = ids[start:start + 500]
        notes.update(col.db.all(f"select id, nid from cards where id in ({','.join('?' * len(part))})", *part))
    conf = col.decks.config_dict_for_deck_id(deck_id)
    header = {"id": str(deck_id), "name": deck["name"], "created": int(time.time() * 1000), "source": "anki",
              "taken": taken, "cards": len(ids), "settings": api.deck_presets_get({"preset": {"id": conf["id"]}})["settings"]}
    temp = path + ".part"
    try:
        with open(temp, "wb") as f:
            def put(kind: int, data: bytes) -> None:
                f.write(struct.pack("<BI", kind, len(data)) + data)

            def put_json(kind: int, value) -> None:
                put(kind, json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

            f.write(DECK_MAGIC)
            put_json(1, header)
            put(3, b"".join(struct.pack("<QQB", c, notes[c], 0) for c in ids))
            put(4, b"".join(STATE.pack(*s) for s in card_states(col, ids)))
            css: set[str] = set()
            pictures: dict[str, None] = {}
            for start in range(0, len(ids), PACK_IDS):
                part = ids[start:start + PACK_IDS]
                while part:
                    done = 0
                    for kind, data in sections(bytes(api.device_pack({"ids": part, "maxBytes": 1024 * 1024}))):
                        if kind == 1:
                            head = json.loads(data)
                            done = head["done"]
                            pictures.update(dict.fromkeys(head["images"]))
                            fresh = {k: v for k, v in head["css"].items() if k not in css}
                            css.update(fresh)
                            if fresh:
                                put_json(5, fresh)
                            if head["fields"]:
                                put_json(7, head["fields"])
                        else:
                            put(kind, data)
                    part = part[max(done, 1):]
                if progress:
                    progress(min(start + PACK_IDS, len(ids)), len(ids))
            for name in pictures:
                put_picture(api, name, put)
            put(0, b"")
            f.flush()
            os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.remove(temp)
    return len(ids)


def put_picture(api, name: str, put: Callable[[int, bytes], None]) -> None:
    import base64

    try:
        p = api.device_picture({"filename": name})
    except Exception:  # a missing or unreadable picture is left out, as in a sync
        return
    written = name.encode("utf-8")
    put(6, struct.pack("<H", len(written)) + written + struct.pack("<HH", p["width"], p["height"]) + base64.b64decode(p["bits"]))


# ---------------------------------------------------------------- the SD card

def decks_on_card(root: str) -> dict[int, list[tuple[str, dict]]]:
    """The deck files on the card: deck id to (path, header)s."""
    folder = os.path.join(root, FOLDER)
    out: dict[int, list[tuple[str, dict]]] = {}
    for name in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
        header = read_header(os.path.join(folder, name)) if name.endswith(".deck") and not name.startswith(".") else None
        if header:
            out.setdefault(int(header["id"]), []).append((os.path.join(folder, name), header))
    return out


def sync_folder(api, root: str, deck_ids: list[int], progress: Callable[[str, int, int], None] | None = None) -> dict:
    """Both directions with the reader's SD card at root: every review file into Anki, then the
    chosen decks (all of them: another deck of this collection is taken off) to the card. A review
    file goes once a deck file that counts it is written."""
    folder = os.path.join(root, FOLDER)
    os.makedirs(folder, exist_ok=True)
    names = [n for n in sorted(os.listdir(folder)) if not n.startswith(".")]
    result = {"reviews": 0, "cards": 0, "decks": 0, "unreadable": []}
    taken: dict[int, int] = {}
    read: dict[int, list[str]] = {}
    for name in names:
        if not name.endswith(".reviews"):
            continue
        path = os.path.join(folder, name)
        try:
            with open(path, "rb") as f:
                got = parse_reviews(f.read())
        except ValueError:
            result["unreadable"].append(name)
            continue
        result["reviews"] += apply_reviews(api, got)
        taken[got.deck] = max(taken.get(got.deck, 0), got.newest)
        read.setdefault(got.deck, []).append(path)
    old = decks_on_card(root)
    stems: set[str] = set()
    for deck_id in deck_ids:
        deck = api.col.decks.get(deck_id, default=False)
        if not deck:
            continue
        stem = base = file_stem(deck["name"])
        n = 2
        while stem.lower() in stems:  # two names that differ only in characters a file can't have
            stem, n = f"{base} {n}", n + 1
        stems.add(stem.lower())
        path = os.path.join(folder, stem + ".deck")
        before = max((int(h.get("taken", 0)) for _, h in old.get(deck_id, [])), default=0)
        report = (lambda a, b, name=deck["name"]: progress(name, a, b)) if progress else None
        result["cards"] += write_deck(api, deck_id, path, max(taken.get(deck_id, 0), before), report)
        result["decks"] += 1
        # The deck was renamed in Anki, or its reviews are now in the new file.
        for other, header in old.get(deck_id, []):
            if header.get("source") == "anki" and os.path.exists(other) and not os.path.samefile(other, path):
                os.remove(other)
        for reviews in read.get(deck_id, []):
            os.remove(reviews)
    # A deck of this collection that is no longer chosen leaves the card, its reviews read above.
    for deck_id, files in old.items():
        if deck_id in deck_ids or not api.col.decks.get(deck_id, default=False):
            continue
        for other, header in files:
            if header.get("source") == "anki":
                for path in [other, *read.get(deck_id, [])]:
                    if os.path.exists(path):
                        os.remove(path)
    return result
