"""The Anki add-on's files: a deck to the card, reviews back, against real collections."""
import importlib.util
import json
import os
import struct
import sys
import time
import types
import zipfile

import pytest
from anki.collection import Collection

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module")
def df(tmp_path_factory):
    """The built add-on's deck_file, without its menu (that needs Anki desktop)."""
    spec = importlib.util.spec_from_file_location("addon_build", os.path.join(ROOT, "addon", "build.py"))
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    out = tmp_path_factory.mktemp("addon")
    with zipfile.ZipFile(build.build(str(out))) as z:
        z.extractall(out / "fps")
    package = types.ModuleType("fps")
    package.__path__ = [str(out / "fps")]
    sys.modules["fps"] = package
    return importlib.import_module("fps.deck_file")


@pytest.fixture
def api(df, tmp_path):
    from fps.matcha_anki_server.api import Api

    col = Collection(str(tmp_path / "c.anki2"))
    col.set_config("fsrs", True)
    yield Api(col.path, None, col=col)
    col.close()


def add(col, deck, *fronts, back="back"):
    out = []
    for front in fronts:
        note = col.new_note(col.models.by_name("Basic"))
        note["Front"], note["Back"] = front, back
        col.add_note(note, col.decks.id(deck))
        out.append(note.card_ids()[0])
    return out


def answer(col, card, ease):
    c = col.get_card(card)
    c.start_timer()
    col.sched.answerCard(c, ease)


def reviews_file(df, deck, reviews, states=(), leeches=()):
    return (df.REVIEWS_MAGIC + struct.pack("<QIII", deck, len(reviews), len(states), len(leeches)) +
            b"".join(df.REVIEW.pack(*r) for r in reviews) + b"".join(df.STATE.pack(*s) for s in states) +
            b"".join(struct.pack("<QQ", *x) for x in leeches))


def read(df, path):
    data = open(path, "rb").read()
    out = {}
    for kind, body in df.sections(data):
        out.setdefault(kind, []).append(body)
    return out


def test_deck_file(df, api, tmp_path):
    from PIL import Image

    col = api.col
    Image.new("L", (200, 100), 0).save(os.path.join(col.media.dir(), "a b.png"))
    new = add(col, "Bio::Cells", "one", "two <img src='a b.png'>")
    studied, suspended = add(col, "Bio", "three", "four")
    add(col, "Bio2", "not in it")
    answer(col, studied, 4)
    col.sched.suspend_cards([suspended])
    path = str(tmp_path / "d.deck")
    assert df.write_deck(api, col.decks.id("Bio"), path, taken=7) == 3
    got = read(df, path)
    head = json.loads(got[1][0])
    assert (head["name"], head["source"], head["taken"], head["cards"]) == ("Bio", "anki", 7, 3)
    assert head["settings"]["newPerDay"] == 20
    ids = [struct.unpack_from("<QQB", got[3][0], i * 17)[0] for i in range(3)]
    assert set(ids) == {*new, studied} and ids.index(new[0]) < ids.index(new[1])
    state, = [df.State(*df.STATE.unpack(got[4][0]))]
    card = col.get_card(studied)
    assert state.card == studied and state.reps == 1 and state.due - state.last_review == card.ivl
    assert state.stability == pytest.approx(card.memory_state.stability, abs=0.01)
    sides = b"".join(got[2])
    assert b"three" in sides and b"four" not in sides
    name, w, h = got[6][0][2:9], *struct.unpack_from("<HH", got[6][0], 9)
    assert (name, w, h) == (b"a b.png", 200, 100) and len(got[6][0]) == 13 + 25 * 100
    assert got[0] == [b""] and not os.path.exists(path + ".part")


def test_names_with_search_characters(df, api, tmp_path):
    for name in ('a_b*c "d"', "a\\b"):
        add(api.col, name, "x")
        add(api.col, name.replace("_", "x"), "other") if "_" in name else None
        assert df.write_deck(api, api.col.decks.id(name), str(tmp_path / "n.deck")) == 1


def test_file_stem(df):
    assert df.file_stem("A::B/C: d?") == "A - B C d"
    assert df.file_stem("...") == "deck" and df.file_stem("日本語") == "日本語"
    assert len(df.file_stem("日" * 200).encode()) <= 100


def test_reviews_reach_anki_once(df, api):
    col = api.col
    a, b = add(col, "D", "a", "b")
    now = int(time.time() * 1000)
    today = df.day_of(time.time())
    got = df.parse_reviews(reviews_file(df, 1, [(a, now - 5000, 10, 0, 3, 0x80, 7), (a, now - 4000, 4, 0, 3, 0, 60), (b, now, 9, 0, 4, 0, 3),
                                                (12345, now, 1, 0, 3, 0, 1)],
                                        [(a, 3.5, 5.5, today + 4, today, 2, 0, 0), (b, 9.0, 3.0, today + 9, today, 1, 0, 0)]))
    assert got.newest == now
    assert df.apply_reviews(api, got) == 3
    rows = col.db.all("select cid, ease, ivl, time, type from revlog where ease > 0 order by id")
    assert [list(r) for r in rows] == [[a, 3, -600, 7000, 0], [a, 3, 4, 60000, 0], [b, 4, 9, 3000, 0]]
    card = col.get_card(a)
    assert (card.type, card.ivl, card.due - col.sched.today, card.reps) == (2, 4, 4, 2)
    assert card.memory_state.stability == pytest.approx(3.5)
    before = col.db.all("select * from cards"), col.db.scalar("select count() from revlog")
    assert df.apply_reviews(api, got) == 0
    assert before == (col.db.all("select * from cards"), col.db.scalar("select count() from revlog"))


def test_an_interrupted_sync_is_finished_by_the_next(df, api, monkeypatch):
    a, = add(api.col, "D", "a")
    today = df.day_of(time.time())
    got = df.parse_reviews(reviews_file(df, 1, [(a, int(time.time() * 1000) - 1000, 6, 0, 4, 0, 2)], [(a, 6, 5, today + 6, today, 1, 0, 0)]))
    monkeypatch.setattr(api, "set_due_date", lambda _: (_ for _ in ()).throw(RuntimeError("cut")))
    with pytest.raises(RuntimeError):
        df.apply_reviews(api, got)
    monkeypatch.undo()
    assert df.apply_reviews(api, got) == 0
    assert api.col.get_card(a).ivl == 6


def test_two_cards_reviewed_at_the_same_moment(df, api):
    a, b = add(api.col, "D", "a", "b")
    got = df.parse_reviews(reviews_file(df, 1, [(a, 1_700_000_000_000, 1, 0, 3, 0, 1), (b, 1_700_000_000_000, 1, 0, 3, 0, 1)]))
    assert df.apply_reviews(api, got) == 2
    assert df.apply_reviews(api, got) == 0


def test_a_later_review_in_anki_keeps_its_schedule(df, api):
    a, = add(api.col, "D", "a")
    answer(api.col, a, 4)
    due = api.col.get_card(a).due
    today = df.day_of(time.time())
    got = df.parse_reviews(reviews_file(df, 1, [(a, int(time.time() * 1000) - 3_600_000, 1, 0, 3, 0, 1)],
                                        [(a, 1, 5, today + 1, today, 1, 0, 0)]))
    assert df.apply_reviews(api, got) == 1
    assert api.col.get_card(a).due == due


def test_leeches(df, api):
    a, = add(api.col, "D", "a")
    got = df.parse_reviews(reviews_file(df, 1, [(a, 1_700_000_000_000, 1, 0, 1, 2, 1)], [], [(a, api.col.get_card(a).nid)]))
    conf = api.col.decks.config_dict_for_deck_id(api.col.decks.id("D"))
    conf["lapse"]["leechAction"] = 0
    api.col.decks.save(conf)
    df.apply_reviews(api, got)
    assert api.col.get_card(a).note().has_tag("leech") and api.col.get_card(a).queue == -1


def test_a_cut_review_file_is_refused(df):
    with pytest.raises(ValueError):
        df.parse_reviews(reviews_file(df, 1, [(1, 2, 3, 0, 3, 0, 1)])[:-1])
    with pytest.raises(ValueError):
        df.parse_reviews(b"else")


def test_sync_folder(df, api, tmp_path):
    col = api.col
    root = tmp_path / "card"
    root.mkdir()
    a, = add(col, "One", "a")
    add(col, "Two", "b")
    one, two = col.decks.id("One"), col.decks.id("Two")
    folder = root / "flashcards"
    assert df.sync_folder(api, str(root), [one, two])["decks"] == 2
    assert sorted(os.listdir(folder)) == ["One.deck", "Two.deck"]
    # A review, a file of the Mac's own, a broken file, and a deck from elsewhere.
    now = int(time.time() * 1000)
    (folder / "One.reviews").write_bytes(reviews_file(df, one, [(a, now, 4, 0, 4, 0, 5)]))
    (folder / "._One.reviews").write_bytes(b"x")
    (folder / "Bad.reviews").write_bytes(b"x")
    head = b'{"id":"5","source":"apkg"}'
    other = df.DECK_MAGIC + struct.pack("<BI", 1, len(head)) + head
    (folder / "Other.deck").write_bytes(other)
    col.decks.rename(col.decks.get(one), "Uno")
    result = df.sync_folder(api, str(root), [one])
    head = json.dumps({"id": str(one), "source": "apkg", "created": 1}).encode()
    (folder / "Page.deck").write_bytes(df.DECK_MAGIC + struct.pack("<BI", 1, len(head)) + head)
    result = df.sync_folder(api, str(root), [one]) | {"reviews": result["reviews"]}
    assert (folder / "Page.deck").exists()  # not the add-on's to delete
    (folder / "Page.deck").unlink()
    assert (result["reviews"], result["decks"], result["unreadable"]) == (1, 1, ["Bad.reviews"])
    assert sorted(os.listdir(folder)) == ["._One.reviews", "Bad.reviews", "Other.deck", "Uno.deck"]
    assert df.read_header(str(folder / "Uno.deck"))["taken"] == now
    # Without new reviews the file still says which ones it counts.
    df.sync_folder(api, str(root), [one])
    assert df.read_header(str(folder / "Uno.deck"))["taken"] == now
    # Only the letter case of the name changed.
    col.decks.rename(col.decks.get(one), "UNO")
    df.sync_folder(api, str(root), [one])
    assert df.read_header(str(folder / "UNO.deck"))["name"] == "UNO"
