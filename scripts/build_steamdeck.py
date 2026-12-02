"""Build the Steam Deck archive with a pinned, verified relocatable Python."""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile
import tempfile
import urllib.request

from build_debian import ROOT, copy_application
from elitelab import __version__

PYTHON = '3.13.18'
RELEASE = '20261124'
RUNTIME_SHA256 = '86ed5fcc8f99d3d85dad7336af68e914d9ce3559dc760dd6cf1f2d06df6601d5'
RUNTIME_URL = (f'https://github.com/astral-sh/python-build-standalone/releases/download/{RELEASE}/'
               f'cpython-{PYTHON}%2B{RELEASE}-x86_64-unknown-linux-gnu-install_only.tar.gz')


def digest(path):
    value = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(block)
    return value.hexdigest()


def extract_runtime(archive, destination, expected=RUNTIME_SHA256):
    if digest(archive) != expected:
        raise ValueError('Python runtime checksum mismatch; archive was not extracted or executed.')
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        if any(m.name != 'python' and not m.name.startswith('python/') for m in members):
            raise ValueError('Unexpected runtime archive layout')
        tar.extractall(destination, members=members, filter='data')
    (destination / 'python').rename(destination / 'runtime')
    if not (destination / 'runtime/bin/python3').is_file():
        raise ValueError('Python runtime is missing its interpreter')


def archive_tree(source, output):
    """Stable ordering, ownership and timestamps make the same inputs reproducible."""
    with output.open('wb') as raw, gzip.GzipFile(filename='', fileobj=raw, mode='wb', mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode='w') as tar:
            for path in [source, *sorted(source.rglob('*'))]:
                info = tar.gettarinfo(path, arcname=str(Path('EliteLab') / path.relative_to(source)))
                info.uid = info.gid = 0
                info.uname = info.gname = ''
                info.mtime = 0
                if info.isfile():
                    info.mode = 0o755 if path.stat().st_mode & 0o111 else 0o644
                    with path.open('rb') as stream:
                        tar.addfile(info, stream)
                else:
                    if info.isdir():
                        info.mode = 0o755
                    tar.addfile(info)


def build(output, runtime_archive=None):
    if sys.version_info < (3, 13):
        raise RuntimeError('Build with Python 3.13+ for safe runtime archive extraction.')
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    target = output / f'EliteLab-{__version__}-steamdeck-x86_64.tar.gz'
    with tempfile.TemporaryDirectory(prefix='elitelab-deck-build-') as temporary:
        work = Path(temporary)
        runtime = Path(runtime_archive) if runtime_archive else work / 'python.tar.gz'
        if not runtime_archive:
            with urllib.request.urlopen(RUNTIME_URL, timeout=60) as response, runtime.open('wb') as stream:
                shutil.copyfileobj(response, stream)
        app = work / 'EliteLab'
        copy_application(ROOT, app)
        for name in ('steamdeck.sh', 'LICENSE', 'docs/STEAM-DECK.md', 'docs/STEAM-DECK-ACCEPTANCE.md',
                     'installer/debian/manifest.txt'):
            destination = app / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, destination)
        extract_runtime(runtime, app)
        # Upstream licenses remain inside runtime; no pip install or system packages.
        (app / 'steamdeck-runtime.json').write_text(json.dumps({
            'python': PYTHON, 'release': RELEASE, 'url': RUNTIME_URL, 'sha256': RUNTIME_SHA256,
            'target': 'x86_64-unknown-linux-gnu'}, indent=2) + '\n', encoding='ascii')
        archive_tree(app, target)
    target.with_suffix(target.suffix + '.sha256').write_text(digest(target) + '  ' + target.name + '\n', encoding='ascii')
    print(target)
    return target


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', default=ROOT / 'dist')
    parser.add_argument('--runtime-archive', help='Use an already downloaded archive; pinned checksum is still required.')
    args = parser.parse_args()
    build(args.output, args.runtime_archive)
