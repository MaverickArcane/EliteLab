"""Journal tailer.

On start it replays the most recent journal files so modules can rebuild
state, then follows the newest file for new lines and watches the snapshot
files (Status.json, Cargo.json, ...) for changes. Everything is emitted on the
bus:

    journal.<Event>           one journal line (payload: the event dict; ``_replay`` True during replay)
    journal.replay.done       replay finished (payload: number of events replayed)
    journal.file.<Name>       a snapshot file changed (payload: parsed JSON, or None if unreadable)
"""
import glob
import json
import logging
import os
import threading
import time

from . import config

log = logging.getLogger("elitelab.watcher")
SNAPSHOT_FILES = ["Status", "Cargo", "Market", "ModulesInfo", "ShipLocker", "Backpack", "NavRoute", "Shipyard", "Outfitting"]


def journal_files(newest_first=False):
    files = glob.glob(os.path.join(config.JOURNAL_DIR, "Journal.*.log"))
    dated = []
    for fp in files:
        try:
            dated.append((os.path.getmtime(fp), fp))
        except OSError:
            continue
    dated.sort(key=lambda item: item[0], reverse=newest_first)
    return [fp for _, fp in dated]


class JournalWatcher(threading.Thread):
    def __init__(self, bus):
        super().__init__(name="journal-watcher", daemon=True)
        self.bus = bus
        self._stop_event = threading.Event()
        self._file = None
        self._offset = 0
        self._snap_mtime = {}
        # Retired journals: paths we must never switch back to. Filled by
        # replay (older discovered files, incl. outside RECENT_JOURNALS) and
        # by _tick when a newer journal supersedes the active one.
        self._retired = set()
        self.replayed = 0

    # -- replay ------------------------------------------------------------
    def replay(self):
        files = journal_files()
        recent = files[-config.RECENT_JOURNALS:]
        # Older files outside the replay window are retired too, so recovery
        # cannot accidentally treat them as new. Explicit replay resets the set.
        self._retired = set(files[:-1])
        n = 0
        for fp in recent:
            try:
                events, offset = self._read_lines(fp, 0)
            except OSError:
                events, offset = [], 0
            for ev in events:
                ev["_replay"] = True
                self.bus.emit("journal." + ev.get("event", "Unknown"), ev)
                n += 1
        if recent:
            self._file = recent[-1]
            self._offset = offset
        self.replayed = n
        self._check_snapshots(force=True)
        self.bus.emit("journal.replay.done", n)
        log.info("replayed %d events from %d journal files", n, len(recent))

    # -- tail --------------------------------------------------------------
    def run(self):
        self.replay()
        while not self._stop_event.is_set():
            try:
                self._tick()
            except Exception:
                log.exception("watcher tick failed")
            self._stop_event.wait(config.POLL_SECONDS)

    def stop(self):
        self._stop_event.set()

    def _tick(self):
        files = journal_files()
        # A missing active journal must not reactivate previously seen older files.
        candidates = [fp for fp in files if fp not in self._retired]
        if self._file in candidates:
            active = candidates.index(self._file)
            self._retired.update(candidates[:active])
            candidates = candidates[active + 1:]
        try:
            if self._file and not self._tail_current():
                return
            # Catch up through every new journal, preserving event order. A
            # temporary read failure leaves that journal active for the next poll.
            for path in candidates:
                if self._file:
                    self._retired.add(self._file)
                self._file, self._offset = path, 0
                if not self._tail_current():
                    break
        finally:
            self._check_snapshots()

    def _tail_current(self):
        """Drain complete lines; return False when access should be retried."""
        try:
            size = os.path.getsize(self._file)
            offset = 0 if size < self._offset else self._offset
            if size > offset:
                events, offset = self._read_lines(self._file, offset)
            else:
                events = []
        except FileNotFoundError:
            # A removed journal must not block a genuinely new one. Keep the
            # position if no replacement exists, so the same path can recover.
            return True
        except OSError:
            return False
        self._offset = offset
        for ev in events:
            self.bus.emit("journal." + ev.get("event", "Unknown"), ev)
        return True

    def _read_lines(self, fp, offset):
        out = []
        with open(fp, "rb") as f:
            f.seek(offset)
            data = f.read()
        # Only consume complete lines; the game may be mid-write on the last one.
        end = data.rfind(b"\n")
        if end < 0:
            return out, offset
        for line in data[:end].split(b"\n"):
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line.decode("utf-8", "replace"))
            except Exception:
                continue
            if not isinstance(obj, dict):
                continue
            if "event" in obj:
                name = obj["event"]
                if not isinstance(name, str) or not name:
                    continue
            out.append(obj)
        return out, offset + end + 1

    def _check_snapshots(self, force=False):
        for name in SNAPSHOT_FILES:
            fp = os.path.join(config.JOURNAL_DIR, name + ".json")
            try:
                mt = os.path.getmtime(fp)
            except OSError:
                continue
            if not force and self._snap_mtime.get(name) == mt:
                continue
            self._snap_mtime[name] = mt
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    payload = json.load(f)
            except Exception:
                payload = None      # mid-write; next tick will retry because mtime changes again
                self._snap_mtime[name] = None
            if payload is not None:
                self.bus.emit("journal.file." + name, payload)
