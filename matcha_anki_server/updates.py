"""Once a day, asks GitHub for the newest release and says so in the log when it is newer than
this server. Nothing is installed, and the request names only this program. GET /health shows the
answer ("update"). UPDATE_CHECK=off turns it off."""
from __future__ import annotations

import json
import logging
import re
import threading
import urllib.request

from . import __version__

LATEST = "https://api.github.com/repos/eszter007/matcha-anki-server/releases/latest"
DAY = 24 * 3600
RETRY = 3600  # after a check that failed
log = logging.getLogger("matcha_anki_server")


def _numbers(version: str) -> tuple[int, ...] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", version)
    return tuple(int(n) for n in match.groups()) if match else None


def fetch_latest() -> str:
    request = urllib.request.Request(LATEST, headers={"User-Agent": "matcha-anki-server",
                                                      "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(request, timeout=15) as reply:
        return str(json.loads(reply.read(1024 * 1024))["tag_name"])


class UpdateCheck:
    def __init__(self, fetch=fetch_latest, version: str = __version__):
        self.fetch = fetch
        self.version = version
        self.available: str | None = None  # the newer version, without "v"

    def check(self) -> bool:
        """False when the answer could not be had; what an earlier check found is then kept."""
        try:
            latest = _numbers(self.fetch())
        except Exception as error:  # offline, rate-limited, an odd reply: never the server's problem
            log.info("Could not check for updates: %s", error)
            return False
        if latest is None:
            return False
        newer = ".".join(map(str, latest)) if latest > _numbers(self.version) else None
        if newer and newer != self.available:
            log.warning("Version %s is available (this is %s): "
                        "https://github.com/eszter007/matcha-anki-server/releases", newer, self.version)
        self.available = newer
        return True

    def start(self) -> None:
        def run():
            pause = threading.Event()
            while True:
                pause.wait(DAY if self.check() else RETRY)

        threading.Thread(target=run, name="updates", daemon=True).start()
