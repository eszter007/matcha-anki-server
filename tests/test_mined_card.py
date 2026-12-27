import pytest

from matcha_anki_server import ankiweb, mined_card
from matcha_anki_server.api import Api

FIELDS = ["Word", "Reading", "Sentence", "Definition", "Book", "Author", "Date", "Dictionary", "Furigana"]


def make(api, front=mined_card.PLAIN_FRONT, back=mined_card.PLAIN_BACK, css=""):
    return api.call("noteTypes.create", {"name": mined_card.NOTE_TYPE, "fields": [{"name": f} for f in FIELDS],
                                         "templates": [{"name": "Card 1", "questionHtml": front, "answerHtml": back}],
                                         "css": css})


@pytest.fixture
def api(tmp_path):
    a = Api(str(tmp_path / "collection.anki2"), None)
    yield a
    a.col.close()


def test_the_plain_note_type_gets_the_design(api):
    made = make(api)
    assert "#matcha" in made["css"] and 'id="matcha"' in made["templates"][0]["questionHtml"]
    assert not mined_card.restyle(api.col)  # once


@pytest.mark.parametrize("own", [{"css": ".card { color: red; }"}, {"front": "{{Word}}"}])
def test_an_own_design_stays(api, own):
    made = make(api, **own)
    assert "#matcha" not in made["css"]


def test_a_sync_restyles_and_sends_it(api, monkeypatch):
    make(api, css=" x")
    model = api.col.models.by_name(mined_card.NOTE_TYPE)
    model["css"] = ""
    api.col.models.update_dict(model)
    schema = api.col.db.scalar("select scm from col")
    syncs = []
    monkeypatch.setattr(ankiweb, "sync", lambda col, _settings: syncs.append(1) or col)
    api.sync_settings = object()
    for _ in range(2):
        api.call("collection.sync", {})
    assert len(syncs) == 3  # the first sync restyles and syncs again, the second has nothing to do
    assert "#matcha" in api.col.models.by_name(mined_card.NOTE_TYPE)["css"]
    assert api.col.db.scalar("select scm from col") == schema  # no full sync needed
