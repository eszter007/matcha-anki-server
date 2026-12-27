import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from matcha_anki_server import __version__
from matcha_anki_server.server import make_handler
from matcha_anki_server.updates import UpdateCheck


@pytest.mark.parametrize("tag, available", [("v0.1.2", "0.1.2"), ("v0.1.10", "0.1.10"), ("v0.1.9", None),
                                            ("v0.1.1", None), ("0.2.0", "0.2.0")])
def test_only_a_newer_release_counts(tag, available):
    updates = UpdateCheck(lambda: tag, version="0.1.9" if tag == "v0.1.10" or tag == "v0.1.9" else "0.1.1")
    assert updates.check()
    assert updates.available == available


def test_a_failed_check_keeps_the_last_answer():
    answers = iter(["v9.0.0", None, "nightly"])

    def fetch():
        answer = next(answers)
        if answer is None:
            raise OSError("offline")
        return answer

    updates = UpdateCheck(fetch)
    assert updates.check() and updates.available == "9.0.0"
    assert not updates.check() and updates.available == "9.0.0"
    assert not updates.check() and updates.available == "9.0.0"


def test_health_shows_version_and_update():
    updates = UpdateCheck(lambda: "v9.0.0")
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler({}, "k" * 16, updates))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        def health():
            with urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/health", timeout=5) as reply:
                return json.load(reply)

        assert health() == {"ok": True, "version": __version__, "update": None}
        updates.check()
        assert health()["update"] == "9.0.0"
    finally:
        server.shutdown()
        server.server_close()
