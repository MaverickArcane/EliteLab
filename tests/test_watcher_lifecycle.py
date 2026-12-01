"""The journal watcher preserves events across rotation and shuts down cleanly."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from elitelab.core import config
from elitelab.core.bus import EventBus
from elitelab.core.watcher import JournalWatcher


class WatcherLifecycleTests(unittest.TestCase):
    def test_rotation_waits_for_unreadable_tail_and_keeps_snapshots_live(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, 'JOURNAL_DIR', tmp):
            old = Path(tmp, 'Journal.1.log')
            old.write_bytes(b'{"event":"First"}\n')
            bus = EventBus()
            seen = []
            bus.on('journal.*', lambda name, event: seen.append((name, event)))
            watcher = JournalWatcher(bus)
            watcher.replay()
            seen.clear()
            with old.open('ab') as stream:
                stream.write(b'{"event":"LastOld"}\n')
            new = Path(tmp, 'Journal.2.log')
            new.write_bytes(b'{"event":"FirstNew"}\n')
            os.utime(old, (100, 100))
            os.utime(new, (200, 200))
            Path(tmp, 'Status.json').write_text('{"Flags":42}', encoding='utf-8')
            real_open = open

            def temporarily_locked(path, *args, **kwargs):
                if str(path) == str(old):
                    raise PermissionError('journal temporarily locked')
                return real_open(path, *args, **kwargs)

            with patch('builtins.open', side_effect=temporarily_locked):
                watcher._tick()
            self.assertEqual(seen, [('journal.file.Status', {'Flags': 42})])
            watcher._tick()
            watcher._tick()
            self.assertEqual([name for name, _ in seen],
                             ['journal.file.Status', 'journal.LastOld', 'journal.FirstNew'])

    def test_reads_each_journal_created_between_polls(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, 'JOURNAL_DIR', tmp):
            old = Path(tmp, 'Journal.1.log')
            old.write_bytes(b'{"event":"First"}\n')
            os.utime(old, (100, 100))
            bus = EventBus()
            seen = []
            bus.on('journal.*', lambda name, event: seen.append(name))
            watcher = JournalWatcher(bus)
            watcher.replay()
            seen.clear()
            for index, event in ((2, 'Middle'), (3, 'Newest')):
                path = Path(tmp, f'Journal.{index}.log')
                path.write_text('{"event":"' + event + '"}\n', encoding='utf-8')
                os.utime(path, (index * 100, index * 100))
            watcher._tick()
            watcher._tick()
            self.assertEqual(seen, ['journal.Middle', 'journal.Newest'])

    def test_rotation_drains_truncated_old_journal(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, 'JOURNAL_DIR', tmp):
            old = Path(tmp, 'Journal.1.log')
            old.write_bytes(b'{"event":"LongOriginalRecordBeforeTruncation"}\n')
            bus = EventBus()
            seen = []
            bus.on('journal.*', lambda name, event: seen.append(name))
            watcher = JournalWatcher(bus)
            watcher.replay()
            seen.clear()
            old.write_bytes(b'{"event":"LastOld"}\n')
            new = Path(tmp, 'Journal.2.log')
            new.write_bytes(b'{"event":"FirstNew"}\n')
            os.utime(old, (100, 100))
            os.utime(new, (200, 200))
            watcher._tick()
            watcher._tick()
            self.assertEqual(seen, ['journal.LastOld', 'journal.FirstNew'])

    def test_rotation_drains_old_file_before_new_events(self):
        for partial in (False, True):
            with self.subTest(partial=partial), tempfile.TemporaryDirectory() as tmp:
                with patch.object(config, 'JOURNAL_DIR', tmp):
                    old = Path(tmp, 'Journal.1.log')
                    old.write_bytes(b'{"event":"First"}\n' +
                                    (b'{"event":"Last' if partial else b''))
                    bus = EventBus()
                    seen = []
                    bus.on('journal.*', lambda name, event: seen.append((name, event)))
                    watcher = JournalWatcher(bus)
                    watcher.replay()
                    seen.clear()

                    # Finish the old journal and start the next between polls.
                    with old.open('ab') as stream:
                        stream.write(b'Old"}\n' if partial else b'{"event":"LastOld"}\n')
                    new = Path(tmp, 'Journal.2.log')
                    new.write_bytes(b'{"event":"FirstNew"}\n{"event":"Sec')
                    os.utime(old, (100, 100))
                    os.utime(new, (200, 200))
                    watcher._tick()
                    watcher._tick()
                    self.assertEqual([name for name, _ in seen],
                                     ['journal.LastOld', 'journal.FirstNew'])
                    self.assertTrue(all('_replay' not in event for _, event in seen))

                    with new.open('ab') as stream:
                        stream.write(b'ondNew"}\n')
                    watcher._tick()
                    watcher._tick()
                    self.assertEqual([name for name, _ in seen],
                                     ['journal.LastOld', 'journal.FirstNew', 'journal.SecondNew'])

    def test_rotation_continues_when_old_file_was_removed(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(config, 'JOURNAL_DIR', tmp):
            old = Path(tmp, 'Journal.1.log')
            old.write_bytes(b'{"event":"First"}\n')
            bus = EventBus()
            seen = []
            bus.on('journal.*', lambda name, event: seen.append(name))
            watcher = JournalWatcher(bus)
            watcher.replay()
            seen.clear()
            old.unlink()
            Path(tmp, 'Journal.2.log').write_bytes(b'{"event":"Next"}\n')
            watcher._tick()
            self.assertEqual(seen, ['journal.Next'])

    def test_stopped_watcher_can_be_joined_and_inspected(self):
        watcher = JournalWatcher(Mock())
        watcher.replay = Mock()
        watcher.start()
        self.assertTrue(watcher.is_alive())
        watcher.stop()
        watcher.join(timeout=5)
        self.assertFalse(watcher.is_alive())
        watcher.join(timeout=1)


if __name__ == '__main__':
    unittest.main()
