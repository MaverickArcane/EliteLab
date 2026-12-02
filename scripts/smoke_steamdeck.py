"""Exercise the actual Deck release archive with an isolated real user service.

Requires Linux, Python 3.13+ and a running systemd user manager. No player service
is stopped; the unique fixture unit and temporary home are removed afterward.
"""
import argparse
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import urllib.error
import urllib.request
import uuid


def smoke(archive):
    archive = Path(archive).resolve()
    checksum = archive.with_suffix(archive.suffix + '.sha256').read_text().split()[0]
    with archive.open('rb') as stream:
        actual = hashlib.file_digest(stream, 'sha256').hexdigest()
    if actual != checksum:
        raise ValueError('Release checksum mismatch')
    unit = 'elitelab-deck-package-fixture-' + uuid.uuid4().hex + '.service'

    def control(*args, check=True):
        return subprocess.run(['systemctl', '--user', *args], capture_output=True, text=True, check=check)

    with tempfile.TemporaryDirectory(prefix='elitelab-deck-package-') as temporary:
        work = Path(temporary)
        with tarfile.open(archive) as tar:
            tar.extractall(work, filter='data')
        source = work / 'EliteLab'
        # Only dirname is needed from PATH. The launcher must select bundled Python.
        binpath = work / 'minimal-bin'
        binpath.mkdir()
        (binpath / 'dirname').symlink_to(shutil.which('dirname'))
        env = {**os.environ, 'PATH': str(binpath)}
        subprocess.run(['/bin/sh', str(source / 'steamdeck.sh'), '--help'], env=env, check=True, capture_output=True)
        sys.path.insert(0, str(source))
        sd = importlib.import_module('elitelab.steamdeck')
        sd.UNIT = unit
        home = work / 'Deck home & 100% $fixture'
        deck = sd.Deck(home)
        journals = home / 'SD card/journals'
        journals.mkdir(parents=True)
        journal = journals / 'Journal.fixture.log'
        journal.write_text('\n'.join(json.dumps(e) for e in [
            {'timestamp': '2026-12-02T22:00:00Z', 'event': 'Fileheader', 'gameversion': '4.4.1'},
            {'timestamp': '2026-12-02T22:00:01Z', 'event': 'Commander', 'Name': 'DeckPackageFixture', 'FID': 'F000000'},
            {'timestamp': '2026-12-02T22:00:02Z', 'event': 'Location', 'StarSystem': 'Fixture Start', 'StarPos': [0, 0, 0]}
        ]) + '\n')
        with socket.socket() as listener:
            listener.bind(('127.0.0.1', 0))
            port = listener.getsockname()[1]
        # Restrict this fixture listener to loopback before first install.
        sd.write_private(deck.settings, json.dumps({'host': '127.0.0.1'}))
        original_write = deck.write_launchers
        original_wait = deck.wait_ready

        def write_launchers(python=None):
            original_write(python)
            text = deck.unit.read_text().replace('[Service]\n', '[Service]\nEnvironment=' +
                sd.unit_quote('HOME=' + str(home)).replace('$$', '$') + '\nEnvironment=ELITELAB_OFFLINE=1\n')
            sd.write_private(deck.unit, text)

        def systemctl(*args, check=True):
            if args[0] == 'daemon-reload' and deck.unit.exists():
                control('link', '--runtime', str(deck.unit))
            return control(*args, check=check)

        deck.write_launchers = write_launchers
        deck.systemctl = systemctl
        deck.wait_ready = lambda: original_wait(timeout=8)
        base = f'http://127.0.0.1:{port}'

        def request(path, token=None, cookie=None, body=None):
            headers = {'Content-Type': 'application/json'}
            if token:
                headers['Authorization'] = 'Bearer ' + token
            if cookie:
                headers['Cookie'] = cookie
            return urllib.request.urlopen(urllib.request.Request(base + path, headers=headers,
                data=json.dumps(body).encode() if body is not None else None), timeout=2)

        try:
            with deck.locked():
                deck.install(source, journal=journals, port=port, autostart=False)
            token = deck.token()
            with request('/api/login', body={'token': token}) as response:
                cookie = response.headers['Set-Cookie'].split(';')[0]
            with request('/api/state', cookie=cookie) as response:
                assert json.load(response)['journal']['cmdr'] == 'DeckPackageFixture'
            plan = deck.root / 'data/fixture-plan.json'
            plan.write_text('{"preserve":"fixture plan"}')
            first = deck.current.resolve()
            with deck.locked():
                deck.install(source)
            assert deck.current.resolve() != first and deck.token() == token
            # Failed new code must restore the previous working app and real service.
            main = source / 'elitelab/__main__.py'
            original = main.read_bytes()
            main.write_text('raise RuntimeError("synthetic broken release")\n')
            previous = deck.current.resolve()
            try:
                with deck.locked():
                    deck.install(source)
            except RuntimeError:
                pass
            else:
                raise AssertionError('Broken release unexpectedly became ready')
            main.write_bytes(original)
            assert deck.current.resolve() == previous
            original_wait(timeout=10)
            # Suppress the local credential display in retained fixture output.
            deck.phone = lambda **kw: None
            deck.reset_token()
            for kwargs in ({'token': token}, {'cookie': cookie}):
                try:
                    request('/api/state', **kwargs)
                except urllib.error.HTTPError as error:
                    assert error.code == 401
                    error.close()
                else:
                    raise AssertionError('Old credential/session remained valid')
            with request('/api/state', token=deck.token()) as response:
                assert json.load(response)['journal']['cmdr'] == 'DeckPackageFixture'
            # Delete the extracted download: service and controls must use the installed runtime.
            shutil.rmtree(source)
            deck.control('restart')
            assert plan.read_text() == '{"preserve":"fixture plan"}'
            deck.control('stop')
            with deck.locked():
                deck.uninstall()
            assert plan.exists() and deck.credential.exists() and not deck.current.exists()
            print('PASS: actual Deck archive, bundled runtime without system Python, authenticated journal, real install/update/rollback, token/session revocation, download removal, restart and retained player data.')
        finally:
            control('disable', '--runtime', '--now', unit, check=False)
            control('reset-failed', unit, check=False)
            control('daemon-reload', check=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive')
    smoke(parser.parse_args().archive)
