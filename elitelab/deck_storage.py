"""Durable local installer writes and retryable rollback records."""
import errno
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import uuid


def sync_dir(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def sync_tree(path):
    for folder, _, files in os.walk(path, followlinks=False):
        for name in files:
            target = Path(folder) / name
            if not target.is_symlink():
                with target.open('rb') as stream:
                    os.fsync(stream.fileno())
        sync_dir(folder)


def read_json(path):
    if not path.exists():
        return {}
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(value, dict):
            raise ValueError('expected an object')
        return value
    except (ValueError, UnicodeError) as error:
        raise ValueError(f'Cannot read {path}. Restore its backup before continuing: {error}') from None


def write_private(path, text, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.elitelab-')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
        sync_dir(path.parent)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class Transaction:
    """Back up controls/config before stopping the old service; never back up player data.

    A committed record is renamed away before cleanup. Interrupted rollback can
    retry: consumed backups are checked against their saved digest. On the usual
    single home filesystem, restoring backups uses rename and needs no data blocks.
    """
    def __init__(self, folder, files):
        self.folder = Path(folder)
        self.files = files

    def begin(self, state):
        if self.folder.exists():
            raise RuntimeError('An interrupted operation needs recovery first.')
        temporary = Path(tempfile.mkdtemp(prefix='.prepare-', dir=self.folder.parent))
        try:
            snapshots = {}
            for key, path in self.files.items():
                if path.is_symlink():
                    raise ValueError(f'Refusing to replace a symbolic link: {path}')
                if path.exists():
                    data = path.read_bytes()
                    target = temporary / key
                    with target.open('wb') as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                    target.chmod(path.stat().st_mode & 0o777)
                    snapshots[key] = hashlib.sha256(data).hexdigest()
                else:
                    snapshots[key] = None
            write_private(temporary / 'record.json', json.dumps({'state': state, 'files': snapshots}))
            if state.get('previous'):
                (temporary / 'previous-link').symlink_to(state['previous'])
            sync_dir(temporary)
            os.replace(temporary, self.folder)
            sync_dir(self.folder.parent)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)

    def read(self):
        record = read_json(self.folder / 'record.json')
        if set(record.get('files', {})) != set(self.files) or not isinstance(record.get('state'), dict):
            raise ValueError('Invalid recovery record; keep its backups and restore manually.')
        return record

    def restore_files(self):
        for key, digest in self.read()['files'].items():
            target, backup = self.files[key], self.folder / key
            if digest is None:
                target.unlink(missing_ok=True)
            elif backup.exists():
                if hashlib.sha256(backup.read_bytes()).hexdigest() != digest:
                    raise ValueError('Recovery backup checksum mismatch: ' + key)
                target.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.replace(backup, target)
                except OSError as error:
                    if error.errno != errno.EXDEV:
                        raise
                    # Homes with separately mounted config/data directories.
                    write_private(target, backup.read_text(encoding='utf-8'), backup.stat().st_mode & 0o777)
            elif not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest() != digest:
                raise ValueError('Recovery backup is missing: ' + key)
            if target.parent.exists():
                sync_dir(target.parent)

    def finish(self):
        retired = self.folder.with_name('.finished-' + uuid.uuid4().hex)
        os.replace(self.folder, retired)
        sync_dir(self.folder.parent)
        # Cleanup is not part of the commit; failure cannot undo a ready install.
        shutil.rmtree(retired, ignore_errors=True)
