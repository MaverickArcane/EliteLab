"""Watcher resilience: malformed records, missing files, stat races, truncation, retirement."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from elitelab.core import config
from elitelab.core.bus import EventBus
from elitelab.core.watcher import JournalWatcher, journal_files


FIXTURE = Path(__file__).parent / "fixtures" / "journals" / "resilience" / "Journal.1.log"
EXPECTED_NAMES = ["journal.Valid1", "journal.Unknown", "journal.Valid2"]


class WatcherResilienceTests(unittest.TestCase):
    def _make_watcher(self):
        bus = EventBus()
        seen = []
        bus.on("journal.*", lambda name, event: seen.append((name, event)))
        return JournalWatcher(bus), seen

    def test_replay_skips_malformed_and_nonobject_records(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            Path(tmp, "Journal.1.log").write_bytes(FIXTURE.read_bytes())
            watcher, seen = self._make_watcher()
            watcher.replay()
            journal = [(n, e) for n, e in seen if n.startswith("journal.") and n != "journal.replay.done"]
            self.assertEqual([n for n, _ in journal], EXPECTED_NAMES)
            for _, ev in journal:
                self.assertTrue(ev.get("_replay"))
            done = [p for n, p in seen if n == "journal.replay.done"]
            self.assertEqual(done, [len(EXPECTED_NAMES)])
            self.assertEqual(watcher.replayed, len(EXPECTED_NAMES))
            seen.clear()
            watcher._tick()
            self.assertEqual(seen, [])

    def test_live_batch_skips_malformed_and_nonobject_records(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            fp = Path(tmp, "Journal.1.log")
            fp.write_bytes(b"")
            watcher, seen = self._make_watcher()
            watcher.replay()
            seen.clear()
            with fp.open("ab") as stream:
                stream.write(FIXTURE.read_bytes())
            watcher._tick()
            journal = [(n, e) for n, e in seen if n.startswith("journal.")]
            self.assertEqual([n for n, _ in journal], EXPECTED_NAMES)
            for _, ev in journal:
                self.assertNotIn("_replay", ev)
            seen.clear()
            watcher._tick()
            self.assertEqual(seen, [])

    def test_partial_valid_line_completed_later(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            fp = Path(tmp, "Journal.1.log")
            fp.write_bytes(b"")
            watcher, seen = self._make_watcher()
            watcher.replay()
            seen.clear()
            with fp.open("ab") as stream:
                stream.write(b'{"event":"Part')
            watcher._tick()
            self.assertEqual(seen, [])
            with fp.open("ab") as stream:
                stream.write(b'ial"}\n')
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.Partial"])
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.Partial"])

    def test_missing_journal_snapshot_delivery_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            fp = Path(tmp, "Journal.1.log")
            fp.write_bytes(b'{"event":"First"}\n')
            status = Path(tmp, "Status.json")
            status.write_text('{"Flags":1}', encoding="utf-8")
            os.utime(status, (100, 100))
            watcher, seen = self._make_watcher()
            watcher.replay()
            seen.clear()

            with fp.open("ab") as stream:
                stream.write(b'{"event":"BeforeGone"}\n')
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.BeforeGone"])

            fp.unlink()
            status.write_text('{"Flags":2}', encoding="utf-8")
            os.utime(status, (200, 200))
            seen.clear()
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.file.Status"])
            self.assertEqual(seen[0][1], {"Flags": 2})

            fp.write_bytes(b'{"event":"First"}\n{"event":"BeforeGone"}\n{"event":"AfterReturn"}\n')
            seen.clear()
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.AfterReturn"])
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.AfterReturn"])

    def test_getsize_permission_error_still_delivers_snapshots_and_recovers(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            fp = Path(tmp, "Journal.1.log")
            fp.write_bytes(b'{"event":"Seed"}\n')
            status = Path(tmp, "Status.json")
            status.write_text('{"Flags":1}', encoding="utf-8")
            os.utime(status, (100, 100))
            watcher, seen = self._make_watcher()
            watcher.replay()
            seen.clear()

            with fp.open("ab") as stream:
                stream.write(b'{"event":"Held"}\n')
            status.write_text('{"Flags":2}', encoding="utf-8")
            os.utime(status, (200, 200))
            real_getsize = os.path.getsize
            target = str(fp)

            def flaky(path):
                if str(path) == target:
                    raise PermissionError(path)
                return real_getsize(path)

            with patch("os.path.getsize", side_effect=flaky):
                watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.file.Status"])
            self.assertEqual(seen[0][1], {"Flags": 2})

            seen.clear()
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.Held"])
            seen.clear()
            watcher._tick()
            self.assertEqual(seen, [])

    def test_truncation_resets_offset(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            fp = Path(tmp, "Journal.1.log")
            fp.write_bytes(b'{"event":"Old1"}\n{"event":"Old2"}\n')
            watcher, seen = self._make_watcher()
            watcher.replay()
            seen.clear()
            fp.write_bytes(b'{"event":"New"}\n')
            watcher._tick()
            self.assertEqual([n for n, _ in seen], ["journal.New"])

    def test_journal_files_skips_stat_race(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            a = Path(tmp, "Journal.1.log")
            b = Path(tmp, "Journal.2.log")
            c = Path(tmp, "Journal.3.log")
            for p in (a, b, c):
                p.write_bytes(b"")
            os.utime(a, (100, 100))
            os.utime(b, (200, 200))
            os.utime(c, (300, 300))
            real_getmtime = os.path.getmtime

            for err in (FileNotFoundError, PermissionError):
                def flaky(path, _err=err, _target=str(b)):
                    if str(path) == _target:
                        raise _err(path)
                    return real_getmtime(path)
                with self.subTest(err=err.__name__, order="oldest_first"):
                    with patch("os.path.getmtime", side_effect=flaky):
                        files = journal_files()
                    self.assertEqual(files, [str(a), str(c)])
                with self.subTest(err=err.__name__, order="newest_first"):
                    with patch("os.path.getmtime", side_effect=flaky):
                        files = journal_files(newest_first=True)
                    self.assertEqual(files, [str(c), str(a)])

    def test_journal_files_does_not_swallow_unrelated_errors(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            Path(tmp, "Journal.1.log").write_bytes(b"")

            def broken(path):
                raise RuntimeError("boom")

            with patch("os.path.getmtime", side_effect=broken):
                with self.assertRaises(RuntimeError):
                    journal_files()
            self.assertEqual(len(journal_files()), 1)

    def test_missing_active_journal_does_not_reactivate_older_journal(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            older = Path(tmp, "Journal.1.log")
            active = Path(tmp, "Journal.2.log")
            older.write_bytes(b'{"event":"OlderSession"}\n')
            active.write_bytes(b'{"event":"ActiveSession"}\n')
            os.utime(older, (100, 100))
            os.utime(active, (200, 200))
            status = Path(tmp, "Status.json")
            status.write_text('{"Flags":1}', encoding="utf-8")
            os.utime(status, (100, 100))
            with patch.object(config, "RECENT_JOURNALS", 1):
                watcher, seen = self._make_watcher()
                watcher.replay()
                seen.clear()
                active.unlink()
                status.write_text('{"Flags":2}', encoding="utf-8")
                os.utime(status, (300, 300))
                watcher._tick()
                self.assertEqual([n for n, _ in seen], ["journal.file.Status"])
                self.assertEqual(seen[0][1], {"Flags": 2})
                seen.clear()
                watcher._tick()
                self.assertEqual(seen, [])

                active.write_bytes(b'{"event":"ActiveSession"}\n{"event":"AfterReturn"}\n')
                os.utime(active, (200, 200))
                watcher._tick()
                self.assertEqual([n for n, _ in seen], ["journal.AfterReturn"])
                seen.clear()
                watcher._tick()
                self.assertEqual(seen, [])

    def test_getmtime_failure_with_older_journal_present_does_not_reactivate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            older = Path(tmp, "Journal.1.log")
            active = Path(tmp, "Journal.2.log")
            older.write_bytes(b'{"event":"OlderSession"}\n')
            active.write_bytes(b'{"event":"ActiveSession"}\n')
            os.utime(older, (100, 100))
            os.utime(active, (200, 200))
            status = Path(tmp, "Status.json")
            status.write_text('{"Flags":1}', encoding="utf-8")
            os.utime(status, (100, 100))
            with patch.object(config, "RECENT_JOURNALS", 1):
                watcher, seen = self._make_watcher()
                watcher.replay()
                seen.clear()
                status.write_text('{"Flags":2}', encoding="utf-8")
                os.utime(status, (300, 300))
                real_getmtime = os.path.getmtime
                target = str(active)

                def flaky(path):
                    if str(path) == target:
                        raise PermissionError(path)
                    return real_getmtime(path)

                with patch("os.path.getmtime", side_effect=flaky):
                    watcher._tick()
                self.assertEqual([n for n, _ in seen], ["journal.file.Status"])
                self.assertEqual(seen[0][1], {"Flags": 2})

                seen.clear()
                with active.open("ab") as stream:
                    stream.write(b'{"event":"Held"}\n')
                watcher._tick()
                self.assertEqual([n for n, _ in seen], ["journal.Held"])
                seen.clear()
                watcher._tick()
                self.assertEqual(seen, [])

    def test_rotation_to_new_journal_while_active_absent_does_not_reactivate_retired(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            older = Path(tmp, "Journal.1.log")
            active = Path(tmp, "Journal.2.log")
            older.write_bytes(b'{"event":"OlderSession"}\n')
            active.write_bytes(b'{"event":"ActiveSession"}\n')
            os.utime(older, (100, 100))
            os.utime(active, (200, 200))
            status = Path(tmp, "Status.json")
            status.write_text('{"Flags":1}', encoding="utf-8")
            os.utime(status, (100, 100))
            with patch.object(config, "RECENT_JOURNALS", 1):
                watcher, seen = self._make_watcher()
                watcher.replay()
                seen.clear()
                active.unlink()
                new = Path(tmp, "Journal.3.log")
                new.write_bytes(b'{"event":"NewSession"}\n')
                os.utime(new, (300, 300))
                status.write_text('{"Flags":2}', encoding="utf-8")
                os.utime(status, (400, 400))
                watcher._tick()
                names = [n for n, _ in seen]
                self.assertIn("journal.NewSession", names)
                self.assertNotIn("journal.OlderSession", names)
                self.assertNotIn("journal.ActiveSession", names)
                self.assertIn("journal.file.Status", names)
                status_payloads = [p for n, p in seen if n == "journal.file.Status"]
                self.assertEqual(status_payloads, [{"Flags": 2}])

                # Retired active path reappears; it must not reactivate.
                active.write_bytes(b'{"event":"ActiveSession"}\n')
                os.utime(active, (500, 500))
                seen.clear()
                watcher._tick()
                names = [n for n, _ in seen]
                self.assertNotIn("journal.ActiveSession", names)
                self.assertNotIn("journal.OlderSession", names)
                self.assertNotIn("journal.NewSession", names)
                seen.clear()
                watcher._tick()
                self.assertEqual(seen, [])

    def test_older_journal_discovered_after_replay_does_not_reactivate(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, "JOURNAL_DIR", tmp):
            active = Path(tmp, "Journal.2.log")
            active.write_bytes(b'{"event":"ActiveSession"}\n')
            os.utime(active, (200, 200))
            watcher, seen = self._make_watcher()
            watcher.replay()
            seen.clear()

            older = Path(tmp, "Journal.1.log")
            older.write_bytes(b'{"event":"OlderSession"}\n')
            os.utime(older, (100, 100))
            watcher._tick()
            self.assertEqual(seen, [])
            active.unlink()
            watcher._tick()
            self.assertEqual(seen, [])


if __name__ == "__main__":
    unittest.main()
