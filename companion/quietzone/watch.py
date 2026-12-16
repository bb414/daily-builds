"""Watching a folder: each new or changed file is checked as it lands, and the
answer is written beside it."""

import time
from pathlib import Path

from .files import OPENABLE
from .look import in_words, look_at

ENDING = ".qr.txt"


def _mark(path):
    try:
        about = path.stat()
        return about.st_mtime_ns, about.st_size
    except OSError:
        return None


class Watcher:
    """Remembers what has been checked, so each file is looked at once for
    every change."""

    def __init__(self, folder, distance=None):
        self.folder, self.distance = Path(folder), distance
        self.done, self.landing = {}, {}

    def _waiting(self):
        """Files whose answer is missing or older than they are."""
        for path in sorted(self.folder.iterdir()):
            mark = _mark(path)
            if path.suffix.lower() not in OPENABLE or path.name.startswith((".", "~")) or not mark or not path.is_file():
                continue
            answer = _mark(path.with_name(path.name + ENDING))
            if self.done.get(path) != mark and (path in self.done or not answer or answer[0] < mark[0]):
                yield path, mark

    def once(self, settled=False):
        """Checks what is waiting and yields (path, sightings). Unless settled, a
        file must look the same twice running, so half-copied files are left."""
        waiting = dict(self._waiting())
        ready = [p for p, mark in waiting.items() if settled or self.landing.get(p) == mark]
        self.landing = waiting
        for path in ready:
            sightings = look_at(path, path.name, self.distance)
            path.with_name(path.name + ENDING).write_text("\n\n".join(map(in_words, sightings)) + "\n", encoding="utf-8")
            self.done[path] = waiting[path]
            yield path, sightings

    def forever(self, every):
        while True:
            yield from self.once()
            time.sleep(every)
