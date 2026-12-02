"""Runtime verification and repeatable release archive checks without downloads."""
import importlib.util
import io
import os
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
spec = importlib.util.spec_from_file_location('build_steamdeck', ROOT / 'scripts/build_steamdeck.py')
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


@unittest.skipUnless(sys.version_info >= (3, 13), 'Package builder requires Python 3.13+')
class DeckPackageTests(unittest.TestCase):
    def archive(self, path, name):
        with tarfile.open(path, 'w:gz') as tar:
            entry = tarfile.TarInfo(name)
            data = b'fixture'
            entry.size = len(data)
            tar.addfile(entry, io.BytesIO(data))

    def test_wrong_checksum_rejected_before_extraction(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / 'runtime.tar.gz'
            self.archive(archive, 'python/bin/python3')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                builder.extract_runtime(archive, root, '0' * 64)
            self.assertFalse((root / 'python').exists())

    def test_traversal_and_external_symlinks_are_rejected(self):
        for name, link in (('python/../../escape', None), ('python/bin/python3', '/usr/bin/python3')):
            with self.subTest(name=name, link=link), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                archive = root / 'runtime.tar.gz'
                with tarfile.open(archive, 'w:gz') as tar:
                    entry = tarfile.TarInfo(name)
                    if link:
                        entry.type = tarfile.SYMTYPE
                        entry.linkname = link
                    tar.addfile(entry)
                with self.assertRaises((ValueError, tarfile.FilterError)):
                    builder.extract_runtime(archive, root, builder.digest(archive))

    @unittest.skipUnless(os.name == 'posix', 'Unix executable permission bits')
    def test_archive_is_reproducible_and_keeps_executable_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app = root / 'app'
            app.mkdir()
            executable = app / 'python3'
            executable.write_text('fixture')
            executable.chmod(0o755)
            (app / 'LICENSE').write_text('fixture license')
            first, second = root / 'first.tar.gz', root / 'second.tar.gz'
            builder.archive_tree(app, first)
            builder.archive_tree(app, second)
            self.assertEqual(builder.digest(first), builder.digest(second))
            with tarfile.open(first) as tar:
                self.assertEqual(tar.getmember('EliteLab/python3').mode, 0o755)
                self.assertEqual(tar.getmember('EliteLab/LICENSE').mtime, 0)
