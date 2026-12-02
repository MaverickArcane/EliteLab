"""Isolated home installs with a fake user manager; real authenticated server below."""
import json
import errno
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
import uuid
from unittest.mock import patch

from elitelab.steamdeck import Deck, SOURCE, UNIT, choose_journals, write_private


class UserManager:
    def __init__(self):
        self.active = False
        self.enabled = False
        self.calls = []

    def __call__(self, *args, check=True):
        self.calls.append(args)
        code = 0
        if args[0] == 'is-active':
            code = 0 if self.active else 3
        elif args[0] == 'is-enabled':
            code = 0 if self.enabled else 1
        elif args[0] in ('start', 'restart'):
            self.active = True
        elif args[0] == 'stop':
            self.active = False
        elif args[0] in ('enable', 'disable'):
            self.enabled = args[0] == 'enable'
            if '--now' in args:
                self.active = self.enabled
        return subprocess.CompletedProcess(args, code, '', '')


@unittest.skipUnless(sys.platform.startswith('linux'), 'SteamOS uses Linux user services')
class SteamDeckTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='elitelab-deck-test-')
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'Deck home & 100% $player'
        self.home.mkdir()
        self.deck = Deck(self.home)
        self.manager = UserManager()
        self.deck.systemctl = self.manager
        self.deck.wait_ready = lambda: None
        self.journals = self.home / 'SD card' / 'Elite Dangerous'
        self.journals.mkdir(parents=True)
        shutil.copyfile(SOURCE / 'tests/fixtures/journals/Journal.2026-10-22T100000.01.log',
                        self.journals / 'Journal.fixture.log')

    def install(self):
        with self.deck.locked():
            self.deck.install(journal=self.journals, autostart=True)

    def test_repeat_update_and_removal_preserve_private_data_and_journals(self):
        before = (self.journals / 'Journal.fixture.log').read_bytes()
        self.install()
        first = self.deck.current.resolve()
        token = self.deck.token()
        settings = json.loads(self.deck.settings.read_text())
        settings['future_setting'] = {'keep': True}
        write_private(self.deck.settings, json.dumps(settings))
        data = self.deck.root / 'data'
        data.mkdir()
        (data / 'wishlist.json').write_text('{"synthetic":true}')
        with self.deck.locked():
            self.deck.install()
        self.assertNotEqual(first, self.deck.current.resolve())
        self.assertEqual(token, self.deck.token())
        self.assertEqual(settings, json.loads(self.deck.settings.read_text()))
        self.assertEqual(self.deck.credential.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.deck.conf.stat().st_mode & 0o777, 0o700)
        self.assertEqual(list(self.deck.unit.parent.glob('*.service')), [self.deck.unit])
        unit = self.deck.unit.read_text()
        self.assertIn('WantedBy=default.target', unit)
        self.assertNotIn('graphical-session', unit)
        self.assertIn('RestartForceExitStatus=75', unit)
        self.assertNotIn(token, unit + self.deck.launcher.read_text() + self.deck.desktop.read_text())
        self.assertTrue(self.manager.enabled)
        self.assertTrue(self.manager.active)
        with self.deck.locked():
            self.deck.uninstall()
        self.assertFalse(self.deck.unit.exists())
        self.assertFalse(self.deck.launcher.exists())
        self.assertFalse(self.deck.current.exists())
        self.assertFalse(self.manager.active)
        self.assertEqual((data / 'wishlist.json').read_text(), '{"synthetic":true}')
        self.assertEqual((self.journals / 'Journal.fixture.log').read_bytes(), before)
        self.assertEqual(token, self.deck.token())
        self.install()
        self.assertEqual(token, self.deck.token())
        self.assertEqual(json.loads(self.deck.settings.read_text())['future_setting'], {'keep': True})

    def test_update_preserves_disabled_stopped_service(self):
        self.install()
        self.manager.active = self.manager.enabled = False
        self.manager.calls.clear()
        self.deck.install()
        self.assertFalse(self.manager.active)
        self.assertFalse(self.manager.enabled)
        self.assertNotIn(('restart', UNIT), self.manager.calls)

    def test_interrupted_and_disk_full_updates_restore_settings_without_rewriting_backups(self):
        self.install()
        previous = self.deck.current.resolve()
        settings, token = self.deck.settings.read_bytes(), self.deck.credential.read_bytes()
        for failure in (KeyboardInterrupt(), OSError(errno.ENOSPC, 'fixture disk full')):
            with self.subTest(failure=type(failure).__name__), patch.object(self.deck, 'write_launchers', side_effect=failure):
                with self.assertRaises(type(failure)):
                    with self.deck.locked():
                        self.deck.install(port=18765)
            self.assertEqual(self.deck.current.resolve(), previous)
            self.assertEqual(self.deck.settings.read_bytes(), settings)
            self.assertEqual(self.deck.credential.read_bytes(), token)
            self.assertFalse(self.deck.transaction.folder.exists())
            self.assertTrue(self.manager.active)

    def test_disk_full_during_staging_leaves_old_service_running(self):
        self.install()
        previous = self.deck.current.resolve()
        self.manager.calls.clear()
        with patch('elitelab.steamdeck.copy_application', side_effect=OSError(errno.ENOSPC, 'fixture disk full')):
            with self.assertRaises(OSError):
                self.deck.install()
        self.assertEqual(self.deck.current.resolve(), previous)
        self.assertNotIn(('stop', UNIT), self.manager.calls)
        self.assertFalse(list((self.deck.root / 'releases').glob('.staging-*')))

    def test_retry_cleans_abandoned_staging_without_removing_completed_versions(self):
        self.install()
        previous = self.deck.current.resolve()
        stale = previous.parent / ('.staging-' + 'a' * 32)
        stale.mkdir()
        (stale / 'partial').write_text('interrupted copy')
        self.deck.install()
        self.assertFalse(stale.exists())
        self.assertTrue(previous.exists())

    def test_killed_installer_is_recoverable_by_a_new_process(self):
        self.install()
        previous = self.deck.current.resolve()
        settings = self.deck.settings.read_bytes()
        ready = self.home / 'interrupted-ready'
        script = '''
import sys, time
from pathlib import Path
sys.path.insert(0, str(Path.cwd() / 'tests'))
from test_steamdeck import UserManager
from elitelab.steamdeck import Deck
deck=Deck(sys.argv[1]); manager=UserManager(); manager.active=manager.enabled=True
deck.systemctl=manager
def ready():
    Path(sys.argv[2]).write_text('ready')
    time.sleep(60)
deck.wait_ready=ready
with deck.locked(): deck.install(port=18765)
'''
        child = subprocess.Popen([sys.executable, '-c', script, str(self.home), str(ready)], cwd=SOURCE,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        try:
            for _ in range(150):
                if ready.exists() or child.poll() is not None:
                    break
                time.sleep(.05)
            self.assertTrue(ready.exists(), 'Child never reached the switch-over checkpoint')
            child.kill()
            child.wait(timeout=5)
            self.assertTrue(self.deck.transaction.folder.exists())
            with self.assertRaisesRegex(ValueError, 'Interrupted installation'):
                self.deck.environment()
            with self.deck.locked():
                self.deck.recover()
            self.assertEqual(self.deck.current.resolve(), previous)
            self.assertEqual(self.deck.settings.read_bytes(), settings)
            self.assertFalse(self.deck.transaction.folder.exists())
        finally:
            if child.poll() is None:
                child.kill(); child.wait(timeout=5)
            child.stderr.close()

    def test_concurrent_management_cannot_start_stop_or_rotate_during_install(self):
        self.install()
        with self.deck.locked():
            with self.assertRaisesRegex(ValueError, 'Another EliteLab'):
                self.deck.control('stop')
            with self.assertRaisesRegex(ValueError, 'Another EliteLab'):
                self.deck.reset_token()

    def test_corrupt_settings_are_not_overwritten_or_silently_defaulted(self):
        self.install()
        for text in ('{broken', '[]', '{"port":0}', '{"host":"bad host"}', '{"data_dir":null}'):
            self.deck.settings.write_text(text)
            with self.assertRaises(ValueError):
                self.deck.install()
            with self.assertRaises(ValueError):
                self.deck.environment()
            self.assertEqual(self.deck.settings.read_text(), text)

    def test_uninstall_refuses_to_delete_player_files_inside_application_versions(self):
        self.install()
        player = self.deck.current.resolve() / 'player-data'
        player.mkdir()
        (player / 'wishlist.json').write_text('{"preserve":true}')
        saved = json.loads(self.deck.settings.read_text())
        saved['data_dir'] = str(player)
        self.deck.settings.write_text(json.dumps(saved))
        with self.assertRaisesRegex(ValueError, 'outside'):
            self.deck.uninstall()
        self.assertTrue((player / 'wishlist.json').exists())
        self.assertTrue(self.deck.unit.exists())

    def test_missing_runtime_is_actionable_before_stopping_existing_service(self):
        self.install()
        self.manager.calls.clear()
        with patch('elitelab.steamdeck.sys.executable', str(self.home / 'missing-python')):
            with self.assertRaises(FileNotFoundError):
                self.deck.install()
        self.assertNotIn(('stop', UNIT), self.manager.calls)

    def test_readiness_never_sends_token_to_a_nonlocal_configured_host(self):
        self.install()
        with patch('elitelab.steamdeck.socket.gethostbyname', return_value='192.0.2.1'), patch(
                'elitelab.steamdeck.http.client.HTTPConnection') as connection:
            with self.assertRaisesRegex(RuntimeError, 'not a local address'):
                Deck.wait_ready(self.deck, timeout=.1)
        connection.assert_not_called()

    def test_recovery_can_retry_after_partial_backup_restoration(self):
        self.install()
        original = self.deck.settings.read_bytes()
        self.deck.transaction.begin({'previous': str(self.deck.current.resolve()), 'active': True, 'enabled': True})
        self.deck.settings.write_text('{"port":18765}')
        # Simulate death after one backup rename but before completing recovery.
        os.replace(self.deck.transaction.folder / 'settings', self.deck.settings)
        with self.deck.locked():
            self.deck.recover()
        self.assertEqual(self.deck.settings.read_bytes(), original)

    def test_reset_token_preserves_stopped_state_and_replaces_invalid_credential(self):
        self.install()
        old = self.deck.token()
        self.manager.active = False
        self.deck.credential.write_text('corrupt')
        with patch.object(self.deck, 'phone'):
            self.deck.reset_token()
        self.assertNotEqual(old, self.deck.token())
        self.assertFalse(self.manager.active)
        self.assertEqual(self.deck.credential.stat().st_mode & 0o777, 0o600)

    def test_failed_update_restores_previous_application_and_controls(self):
        self.install()
        previous = self.deck.current.resolve()
        controls = [p.read_bytes() for p in (self.deck.launcher, self.deck.unit, self.deck.desktop)]
        with patch.object(self.deck, 'wait_ready', side_effect=RuntimeError('fixture readiness failure')):
            with self.assertRaisesRegex(RuntimeError, 'readiness failure'):
                self.deck.install()
        self.assertEqual(self.deck.current.resolve(), previous)
        self.assertEqual(controls, [p.read_bytes() for p in (self.deck.launcher, self.deck.unit, self.deck.desktop)])
        self.assertTrue(self.manager.active)
        self.assertTrue(self.manager.enabled)

    def test_foreign_service_and_missing_user_manager_fail_without_install(self):
        write_private(self.deck.unit, '[Service]\nExecStart=/unrelated\n')
        with self.assertRaisesRegex(ValueError, 'unrelated'):
            self.deck.install()
        self.assertFalse(self.deck.current.exists())
        self.deck.unit.unlink()
        with patch.object(self.deck, 'systemctl', side_effect=RuntimeError('No user manager')):
            with self.assertRaisesRegex(RuntimeError, 'No user manager'):
                self.deck.install()
        self.assertFalse(self.deck.root.exists())

    def test_missing_or_public_token_fails_closed_and_inherited_overrides_are_removed(self):
        self.install()
        with patch.dict(os.environ, ELITELAB_AUTH_TOKEN='', ELITELAB_HOST='127.0.0.1', ELITELAB_DATA_DIR='/wrong'):
            env = self.deck.environment()
        self.assertEqual(env['ELITELAB_AUTH_TOKEN'], self.deck.token())
        self.assertNotIn('ELITELAB_HOST', env)
        self.assertNotIn('ELITELAB_DATA_DIR', env)
        self.deck.credential.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'permissions'):
            self.deck.environment()
        self.deck.credential.unlink()
        with self.assertRaises(FileNotFoundError):
            self.deck.install()

    def test_journal_selection_multiple_missing_and_empty_folders(self):
        empty = self.home / 'empty'
        empty.mkdir()
        candidates = [{'path': str(empty), 'exists': True, 'journals': 0, 'newest': None},
                      {'path': str(self.journals), 'exists': True, 'journals': 1, 'newest': 'fixture'}]
        with patch('elitelab.steamdeck.journals.candidates', return_value=candidates), patch(
                'builtins.input', side_effect=['/nonexistent-elitelab-fixture', '1', 'n', '2']):
            self.assertEqual(choose_journals(), str(self.journals))

    def test_setup_shell_missing_or_old_runtime_is_actionable(self):
        fake = self.home / 'old-python'
        fake.write_text('#!/bin/sh\nexit 1\n')
        fake.chmod(0o700)
        result = subprocess.run(['/bin/sh', 'steamdeck.sh', '--python', str(fake)], cwd=SOURCE, capture_output=True, text=True)
        self.assertEqual(result.returncode, 1)
        self.assertIn('user-local runtime', result.stderr)
        self.assertFalse(self.deck.root.exists())

    def test_port_selection_rejects_invalid_and_occupied_ports(self):
        from elitelab.steamdeck import choose_port
        with socket.socket() as occupied, socket.socket() as available:
            occupied.bind(('127.0.0.1', 0))
            available.bind(('127.0.0.1', 0))
            used, free = occupied.getsockname()[1], available.getsockname()[1]
            available.close()
            with patch('builtins.input', side_effect=['bad', '80', str(used), str(free)]):
                self.assertEqual(choose_port(), free)

    @unittest.skipUnless(os.environ.get('ELITELAB_TEST_SYSTEMD') == '1', 'Opt-in real user-service fixture')
    def test_real_user_service_start_restart_crash_and_stop(self):
        self.install()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        saved = json.loads(self.deck.settings.read_text())
        saved.update(host='127.0.0.1', port=port)
        write_private(self.deck.settings, json.dumps(saved))
        name = 'elitelab-deck-fixture-' + uuid.uuid4().hex + '.service'
        unit = Path(self.temp.name) / name
        # The generated unit is used unchanged except for fixture-only HOME and
        # offline provider mode. Never install or restart the player's service.
        from elitelab.steamdeck import unit_quote
        home = unit_quote('HOME=' + str(self.home)).replace('$$', '$')
        text = self.deck.unit.read_text().replace('[Service]\n', '[Service]\nEnvironment=' + home + '\nEnvironment=ELITELAB_OFFLINE=1\n')
        unit.write_text(text)

        def control(*args, check=True):
            return subprocess.run(['systemctl', '--user', *args], capture_output=True, text=True, check=check)

        def health():
            request = urllib.request.Request(f'http://127.0.0.1:{port}/api/health',
                                             headers={'Authorization': 'Bearer ' + self.deck.token()})
            with urllib.request.urlopen(request, timeout=1) as response:
                return json.load(response)

        def ready(previous=None):
            for _ in range(150):
                try:
                    value = health()
                    if value.get('ready') and value['pid'] != previous:
                        return value['pid']
                except OSError:
                    pass
                time.sleep(.1)
            logs = subprocess.run(['journalctl', '--user', '-u', name, '--no-pager'], capture_output=True, text=True).stdout
            self.fail('Fixture service did not start: ' + logs)

        try:
            control('link', '--runtime', str(unit))
            control('start', name)
            pid = ready()
            request = urllib.request.Request(f'http://127.0.0.1:{port}/api/restart', data=b'{}',
                headers={'Authorization': 'Bearer ' + self.deck.token(), 'Content-Type': 'application/json'})
            with urllib.request.urlopen(request, timeout=2):
                pass
            restarted = ready(pid)
            self.assertNotEqual(restarted, pid)
            control('kill', '--signal=SIGKILL', name)
            recovered = ready(restarted)
            self.assertNotEqual(recovered, restarted)
            control('stop', name)
            self.assertNotEqual(control('is-active', name, check=False).returncode, 0)
            print('Real isolated Linux user service: start, settings restart, crash recovery and stop passed.')
        finally:
            control('disable', '--runtime', '--now', name, check=False)
            control('reset-failed', name, check=False)
            control('daemon-reload', check=False)

    def test_manifest_rejects_symlinks_and_ignores_unlisted_files(self):
        from elitelab.steamdeck import copy_application
        source = self.home / 'source'
        shutil.copytree(SOURCE / 'elitelab', source / 'elitelab')
        (source / 'installer/debian').mkdir(parents=True)
        manifest = source / 'installer/debian/manifest.txt'
        manifest.write_text('elitelab/secret.py\n')
        (source / 'elitelab/secret.py').symlink_to(self.journals / 'Journal.fixture.log')
        with self.assertRaisesRegex(ValueError, 'Symlinks'):
            copy_application(source, self.home / 'output')
        self.install()
        self.assertFalse((self.deck.current / 'data').exists())
        self.assertFalse((self.deck.current / 'tests').exists())
        self.assertFalse(list(self.deck.current.rglob('__pycache__')))

    def test_installed_launcher_serves_authenticated_live_journal_and_preserves_plan(self):
        self.install()
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        saved = json.loads(self.deck.settings.read_text())
        saved.update(host='127.0.0.1', port=port)
        write_private(self.deck.settings, json.dumps(saved))
        data = self.deck.root / 'data'
        data.mkdir()
        plan = data / 'wishlist.json'
        plan.write_text('[]')
        env = {k: v for k, v in os.environ.items() if not k.startswith('ELITELAB_')}
        env['HOME'] = str(self.home)
        env['ELITELAB_OFFLINE'] = '1'
        # Installed launcher executes with spaces, shell metacharacters and a fresh environment.
        log = (self.home / 'server.log').open('w')
        process = subprocess.Popen([str(self.deck.launcher), 'run'], env=env, stdout=log, stderr=log)
        base = f'http://127.0.0.1:{port}'
        token = self.deck.token()

        def request(path, body=None, cookie=None, bearer=True):
            headers = {'Authorization': 'Bearer ' + token} if bearer else {}
            if body is not None:
                headers['Content-Type'] = 'application/json'
            if cookie:
                headers['Cookie'] = cookie
            return urllib.request.urlopen(urllib.request.Request(base + path,
                data=json.dumps(body).encode() if body is not None else None, headers=headers), timeout=2)

        try:
            for _ in range(150):
                self.assertIsNone(process.poll(), (self.home / 'server.log').read_text())
                try:
                    with request('/api/health') as response:
                        if json.load(response).get('ready'):
                            break
                except OSError:
                    pass
                time.sleep(.1)
            else:
                self.fail('Installed server did not become ready')
            for path in ('/api/state', '/api/schema', '/events'):
                with self.assertRaises(urllib.error.HTTPError) as error:
                    request(path, bearer=False)
                self.assertEqual(error.exception.code, 401)
                error.exception.close()
            with self.assertRaises(urllib.error.HTTPError) as error:
                request('/api/login', {'token': 'wrong'}, bearer=False)
            self.assertEqual(error.exception.code, 401)
            error.exception.close()
            with request('/api/login', {'token': token}, bearer=False) as response:
                cookie = response.headers['Set-Cookie'].split(';')[0]
            with request('/api/state', cookie=cookie, bearer=False) as response:
                self.assertEqual(json.load(response)['journal']['cmdr'], 'Testpilot')
            with (self.journals / 'Journal.fixture.log').open('a') as stream:
                stream.write('\n' + json.dumps({'timestamp': '2026-12-02T22:00:00Z', 'event': 'FSDJump',
                    'StarSystem': 'Deck Fixture Arrival', 'StarPos': [1, 2, 3], 'JumpDist': 4}) + '\n')
            for _ in range(60):
                with request('/api/state', cookie=cookie, bearer=False) as response:
                    state = json.load(response)
                if state['journal'].get('system') == 'Deck Fixture Arrival':
                    break
                time.sleep(.1)
            self.assertEqual(state['journal']['system'], 'Deck Fixture Arrival')
            self.assertEqual(plan.read_text(), '[]')
            # Normal restart exit is supervised by RestartForceExitStatus=75.
            with request('/api/restart', {}):
                pass
            self.assertEqual(process.wait(timeout=15), 75)
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=15)
            log.close()


if __name__ == '__main__':
    unittest.main()
