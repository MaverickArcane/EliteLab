"""Home-only SteamOS installation and local terminal controls (no dependencies)."""
import argparse
from contextlib import contextmanager
import http.client
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import uuid

from .core import journals

UNIT = 'elitelab-steamdeck.service'
MARKER = '# EliteLab Steam Deck managed file v1'
SOURCE = Path(__file__).resolve().parents[1]
PAYLOAD = ('elitelab', 'modules', 'web', 'LICENSE', 'installer/debian/manifest.txt')


def copy_application(source, destination):
    """Share the release manifest; never copy private checkout files or symlinks."""
    if (source / 'LICENSE').is_symlink():
        raise ValueError('Symlinks are not supported in an application archive.')
    seen = set()
    for name in (source / 'installer/debian/manifest.txt').read_text(encoding='ascii').splitlines():
        path = PurePosixPath(name)
        if (path.is_absolute() or '\\' in name or len(path.parts) < 2 or
                path.parts[0] not in ('elitelab', 'modules', 'web') or
                any(p in ('', '.', '..') for p in name.split('/')) or name in seen or
                path.suffix not in ('.py', '.json', '.js', '.css', '.html')):
            raise ValueError('Invalid application manifest entry: ' + name)
        seen.add(name)
        if any((source / parent).is_symlink() for parent in (path, *path.parents)):
            raise ValueError('Symlinks are not supported in an application archive.')
        target = destination / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target)
    for name in ('elitelab/__main__.py', 'elitelab/steamdeck.py', 'web/index.html', 'modules/setup/module.py'):
        if name not in seen:
            raise ValueError('Incomplete manifest: ' + name)
    shutil.copyfile(source / 'LICENSE', destination / 'LICENSE')


def read_json(path):
    if not path.exists():
        return {}
    value = json.loads(path.read_text(encoding='utf-8'))
    if not isinstance(value, dict):
        raise ValueError(f'Expected a JSON object: {path}. Restore it from backup before continuing.')
    return value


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
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def unit_quote(value):
    # systemd specifiers expand even inside quotes; ExecStart also expands $.
    return '"' + str(value).replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%').replace('$', '$$') + '"'


def desktop_quote(value):
    # Desktop Exec has a separate quoting grammar; no shell is involved.
    value = str(value).replace('\\', '\\\\').replace('"', '\\"').replace('`', '\\`').replace('$', '\\$').replace('%', '%%')
    return '"' + value.replace('\\', '\\\\') + '"'


def ask_yes(prompt, default=True):
    answer = input(prompt + (' [Y/n] ' if default else ' [y/N] ')).strip().lower()
    return (not answer and default) or answer in ('y', 'yes')


def choose_journals(saved=None):
    found = [c for c in journals.candidates(str(Path.home()), extra=[saved]) if c['exists']]
    print('\nElite Dangerous journals (read only):')
    for index, candidate in enumerate(found, 1):
        print(f"  {index}. {candidate['path']} ({candidate['journals']} journals; newest {candidate['newest'] or 'none'})")
    while True:
        answer = input('Choose a number or paste a folder path (Enter keeps the first): ').strip()
        if not answer and found:
            path = found[0]['path']
        elif answer.isdigit() and 1 <= int(answer) <= len(found):
            path = found[int(answer) - 1]['path']
        elif answer:
            path = str(Path(answer).expanduser().absolute())
        else:
            print('Launch Elite Dangerous once, then select its journal folder.')
            continue
        info = journals.describe(path)
        if not info['exists'] or not os.access(path, os.R_OK | os.X_OK):
            print('That folder is missing or unreadable. Mount the SD card or launch the game once.')
            continue
        print(f"Verified {path}: {info['journals']} journal files, newest {info['newest'] or 'none'}.")
        if info['journals'] or ask_yes('No journals yet. Use this folder anyway?', False):
            return path


def choose_port(default=8766):
    while True:
        answer = input(f'Dashboard port [{default}]: ').strip() or str(default)
        try:
            port = int(answer)
            if not 1024 <= port <= 65535:
                raise ValueError
            with socket.socket() as listener:
                listener.bind(('0.0.0.0', port))
            return port
        except ValueError:
            print('Choose a port from 1024 to 65535.')
        except OSError:
            print('That port is unavailable. Choose another, such as 8767. No other server was stopped.')


class Deck:
    def __init__(self, home=None):
        self.home = Path(home or Path.home()).absolute()
        # Fixed home locations also work when Desktop and Gaming Mode use different XDG environments.
        self.root = self.home / '.local/share/elitelab-steamdeck'
        self.conf = self.home / '.config/elitelab-steamdeck'
        self.settings = self.conf / 'settings.json'
        self.credential = self.conf / 'access-token'
        self.current = self.root / 'current'
        self.unit = self.home / '.config/systemd/user' / UNIT
        self.launcher = self.home / '.local/bin/elitelab-deck'
        self.desktop = self.home / '.local/share/applications/elitelab-steamdeck.desktop'

    @contextmanager
    def locked(self):
        import fcntl
        self.conf.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.conf, 0o700)
        with (self.conf / 'install.lock').open('a') as stream:
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise ValueError('Another EliteLab installation or removal is running.') from None
            yield

    def systemctl(self, *args, check=True):
        result = subprocess.run(['systemctl', '--user', *args], capture_output=True, text=True)
        if check and result.returncode:
            raise RuntimeError(f"systemctl --user {' '.join(args)} failed: {result.stderr.strip() or result.stdout.strip()}")
        return result

    def check_owned(self):
        for path in (self.unit, self.launcher, self.desktop):
            if path.is_symlink() or (path.exists() and MARKER not in path.read_text(encoding='utf-8')):
                raise ValueError(f'Refusing to replace an unrelated file: {path}')
        marker = self.root / '.managed'
        if self.root.exists() and (self.root.is_symlink() or marker.is_symlink() or
                                   not marker.is_file() or marker.read_text() != MARKER):
            raise ValueError(f'Unrecognized install directory: {self.root}')
        if (self.root / 'releases').is_symlink():
            raise ValueError('Application releases directory must not be a symlink.')
        if self.current.exists() or self.current.is_symlink():
            if not self.current.is_symlink() or self.current.resolve().parent != self.root / 'releases':
                raise ValueError(f'Unrecognized application link: {self.current}')

    def token(self):
        token = self.credential.read_text(encoding='ascii').strip()
        if len(token) < 32 or not all(c.isalnum() or c in '-_' for c in token):
            raise ValueError('The saved access token is invalid. Restore it or reinstall after backing up settings.')
        if self.credential.stat().st_mode & 0o077:
            raise ValueError('Access token permissions must be private: chmod 600 ' + shlex.quote(str(self.credential)))
        return token

    def install(self, source=SOURCE, journal=None, autostart=None, port=None):
        source = Path(source).resolve()
        for name in PAYLOAD:
            if not (source / name).exists():
                raise ValueError(f'Incomplete source archive: missing {name}')
        self.check_owned()
        self.systemctl('show-environment')  # Fail before copying if there is no user manager.
        saved = read_json(self.settings)
        first = not self.current.exists()
        if not first:
            self.token()  # Never silently rotate a missing or corrupt credential on upgrade.
        if journal is not None:
            journal = str(Path(journal).expanduser().absolute())
            if not journals.describe(journal)['exists'] or not os.access(journal, os.R_OK | os.X_OK):
                raise ValueError('Journal folder must exist and be readable.')
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        write_private(self.root / '.managed', MARKER)
        self.conf.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.conf, 0o700)
        if not self.credential.exists():
            write_private(self.credential, secrets.token_urlsafe(24) + '\n')
        self.token()
        if first:
            for key, value in {'host': '0.0.0.0', 'port': 8766, 'data_dir': str(self.root / 'data')}.items():
                saved.setdefault(key, value)
        if journal is not None:
            saved['journal_dir'] = journal
        if port is not None:
            if isinstance(port, bool) or not isinstance(port, int) or not 1024 <= port <= 65535:
                raise ValueError('Dashboard port must be between 1024 and 65535.')
            saved['port'] = port
        if first or journal is not None or port is not None:
            write_private(self.settings, json.dumps(saved, indent=2) + '\n')
        release = self.root / 'releases' / uuid.uuid4().hex
        release.mkdir(parents=True)
        copy_application(source, release)
        previous = self.current.resolve() if self.current.exists() else None
        active = self.systemctl('is-active', UNIT, check=False).returncode == 0
        old_files = {p: p.read_text(encoding='utf-8') if p.exists() else None for p in (self.unit, self.launcher, self.desktop)}
        enabled = self.systemctl('is-enabled', UNIT, check=False).returncode == 0
        # Stop only this installation's service, after the new copy is complete.
        if previous:
            self.systemctl('stop', UNIT)
        try:
            self.point_to(release)
            self.write_launchers()
            self.systemctl('daemon-reload')
            if autostart is not None:
                self.systemctl('enable' if autostart else 'disable', UNIT)
            if active or first:
                self.systemctl('restart', UNIT)
                self.wait_ready()
        except Exception:
            self.systemctl('stop', UNIT, check=False)
            if previous:
                self.point_to(previous)
            else:
                self.current.unlink(missing_ok=True)
            for path, value in old_files.items():
                if value is None:
                    path.unlink(missing_ok=True)
                else:
                    write_private(path, value, 0o700 if path == self.launcher else 0o600)
            self.systemctl('daemon-reload', check=False)
            self.systemctl('enable' if enabled else 'disable', UNIT, check=False)
            if active:
                self.systemctl('start', UNIT, check=False)
            raise
        print('Installed. Saved settings, access token and data are retained on updates.')

    def point_to(self, release):
        link = self.root / ('.current-' + uuid.uuid4().hex)
        link.symlink_to(release)
        os.replace(link, self.current)

    def write_launchers(self):
        python = str(Path(sys.executable).absolute())
        if any(c in str(self.home) + python for c in '\n\r\x00'):
            raise ValueError('Installation paths cannot contain control characters.')
        launcher = (f'#!/bin/sh\n{MARKER}\n'
                    f'cd {shlex.quote(str(self.current))} || exit 1\n'
                    f'exec {shlex.quote(python)} -m elitelab.steamdeck "$@"\n')
        write_private(self.launcher, launcher, 0o700)
        unit = (f'{MARKER}\n[Unit]\nDescription=EliteLab Steam Deck dashboard\n'
                'StartLimitIntervalSec=0\n\n[Service]\nType=simple\n'
                f'ExecStart=/bin/sh {unit_quote(self.launcher)} run\n'
                'Restart=on-failure\nRestartForceExitStatus=75\nRestartSec=3\nTimeoutStopSec=20\nUMask=0077\n'
                '\n[Install]\nWantedBy=default.target\n')
        write_private(self.unit, unit)
        write_private(self.desktop, f'{MARKER}\n[Desktop Entry]\nType=Application\nName=EliteLab Deck Controls\n'
                      f'Comment=Phone access, startup, logs and updates\nExec={desktop_quote(self.launcher)} menu\n'
                      'Terminal=true\nCategories=Game;\n')

    def environment(self):
        # An inherited dev override must never disable auth or redirect installed player data.
        env = {k: v for k, v in os.environ.items() if not k.startswith('ELITELAB_')}
        env.update(ELITELAB_SETTINGS=str(self.settings), ELITELAB_AUTH_TOKEN=self.token(),
                   ELITELAB_INSTANCE_DIR=str(self.root / 'instance'))
        if 'ELITELAB_OFFLINE' in os.environ:
            env['ELITELAB_OFFLINE'] = os.environ['ELITELAB_OFFLINE']
        return env

    def wait_ready(self, timeout=60):
        settings = read_json(self.settings)
        host = settings.get('host', '0.0.0.0')
        if host == '0.0.0.0':
            host = '127.0.0.1'
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            connection = http.client.HTTPConnection(host, settings.get('port', 8766), timeout=1)
            try:
                connection.request('GET', '/api/health', headers={'Authorization': 'Bearer ' + self.token()})
                response = connection.getresponse()
                # Never forward the private token through an HTTP redirect.
                health = json.load(response) if response.status == 200 else {}
                pid = self.systemctl('show', UNIT, '--property=MainPID', '--value').stdout.strip()
                if isinstance(health, dict) and health.get('ready') and str(health.get('pid')) == pid and pid != '0':
                    return
            except (OSError, ValueError, http.client.HTTPException):
                pass
            finally:
                connection.close()
            time.sleep(0.25)
        raise RuntimeError('Dashboard did not become ready. Check port conflicts and elitelab-deck logs. Previous version restored if present.')

    def phone(self, reveal=False):
        settings = read_json(self.settings)
        port = settings.get('port', 8766)
        print('\nPhone: connect to the same trusted Wi-Fi as the Deck. HTTP does not encrypt traffic.')
        addresses = []
        try:
            result = subprocess.run(['ip', '-j', '-4', 'address', 'show', 'up'], capture_output=True, text=True, check=True)
            for interface in json.loads(result.stdout):
                for item in interface.get('addr_info', []):
                    address = ipaddress.ip_address(item['local'])
                    if not address.is_loopback and item.get('scope') == 'global':
                        addresses.append(str(address))
        except (OSError, ValueError, KeyError, subprocess.CalledProcessError):
            pass
        host = settings.get('host', '0.0.0.0')
        if host != '0.0.0.0':
            print(f'Binding is {host}; phone access requires a reachable address. Change Host in /setup/ if needed.')
        urls = [f'http://{a}:{port}/' for a in dict.fromkeys(addresses)]
        for index, url in enumerate(urls, 1):
            print(f'  {index}. {url}')
        if not urls:
            print('No network address found. Join Wi-Fi, then open Phone access again.')
        print(f'On this Deck: http://127.0.0.1:{port}/ (Settings: /setup/)')
        print(f"Journal folder: {settings.get('journal_dir', 'automatic discovery')}")
        if reveal:
            print('Private login token (enter in the phone login form, never in the URL):\n' + self.token())
        return urls

    def uninstall(self):
        self.check_owned()
        if self.unit.exists():
            self.systemctl('disable', '--now', UNIT)
            self.unit.unlink()
            self.systemctl('daemon-reload')
        for path in (self.launcher, self.desktop, self.current):
            path.unlink(missing_ok=True)
        if (self.root / 'releases').exists():
            shutil.rmtree(self.root / 'releases')
        print(f'Removed the application and service. Data retained in {self.root / "data"}; settings and token in {self.conf}.')
        print('User-wide lingering is unchanged because other services may need it.')

    def menu(self):
        actions = {'1': 'phone', '2': 'start', '3': 'stop', '4': 'restart', '5': 'status', '6': 'logs',
                   '7': 'autostart', '8': 'journals', '9': 'update', '10': 'uninstall', '11': 'linger'}
        while True:
            print('\nEliteLab Deck Controls\n1 Phone URL/login  2 Start  3 Stop  4 Restart  5 Status  6 Logs\n'
                  '7 Automatic start  8 Journal folder  9 Update  10 Remove  11 Mode-switch persistence  0 Exit')
            answer = input('Choose: ').strip()
            if answer == '0':
                return
            try:
                action = actions.get(answer)
                if action == 'phone':
                    urls = self.phone(reveal=True)
                    selection = input('Copy URL number (Enter skips): ').strip()
                    if selection.isdigit() and 1 <= int(selection) <= len(urls):
                        command = ['wl-copy'] if shutil.which('wl-copy') else ['xclip', '-selection', 'clipboard']
                        try:
                            subprocess.run(command, input=urls[int(selection) - 1], text=True, check=True)
                        except (OSError, subprocess.CalledProcessError):
                            print('Clipboard unavailable. Select the displayed URL and press Ctrl+Shift+C.')
                elif action in ('start', 'restart', 'stop'):
                    self.systemctl(action, UNIT)
                    if action != 'stop':
                        self.wait_ready()
                elif action == 'status':
                    print(self.systemctl('status', UNIT, '--no-pager', check=False).stdout)
                    print('Automatic start: ' + self.systemctl('is-enabled', UNIT, check=False).stdout.strip())
                    subprocess.run(['loginctl', 'show-user', str(os.getuid()), '--property=Linger'])
                elif action == 'logs':
                    subprocess.run(['journalctl', '--user', '-u', UNIT, '-n', '80', '--no-pager'])
                elif action == 'autostart':
                    self.systemctl('enable' if ask_yes('Start automatically at login/boot?') else 'disable', UNIT)
                elif action == 'linger':
                    self.linger()
                elif action == 'journals':
                    with self.locked():
                        saved = read_json(self.settings)
                        saved['journal_dir'] = choose_journals(saved.get('journal_dir'))
                        write_private(self.settings, json.dumps(saved, indent=2) + '\n')
                    self.systemctl('restart', UNIT)
                    self.wait_ready()
                elif action == 'update':
                    folder = Path(input('Extracted new EliteLab source folder: ').strip()).expanduser().resolve()
                    if not (folder / 'steamdeck.sh').is_file():
                        raise ValueError('Choose an extracted release containing steamdeck.sh.')
                    subprocess.run(['/bin/sh', str(folder / 'steamdeck.sh'), '--python', sys.executable, 'install'], check=True)
                    print('Reopen Deck Controls to use the updated manager.')
                    return
                elif action == 'uninstall' and ask_yes('Remove application, keeping settings and data?', False):
                    with self.locked():
                        self.uninstall()
                    return
            except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
                print(str(error))

    def linger(self):
        print('Lingering keeps your user service manager alive between Desktop/Gaming logins and starts it at boot.\n'
              'This applies to all your user services. SteamOS may ask for authorization.')
        if ask_yes('Enable lingering for your user?'):
            result = subprocess.run(['loginctl', 'enable-linger'], check=False)
            if result.returncode:
                print('Lingering was not enabled. Automatic start still works at login; mode changes may interrupt the dashboard.\n'
                      'Retry Mode-switch persistence from Desktop Mode after resolving the authorization prompt.')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', nargs='?', default='menu', choices=(
        'install', 'menu', 'run', 'start', 'stop', 'restart', 'status', 'logs', 'phone', 'uninstall'))
    args = parser.parse_args(argv)
    if not sys.platform.startswith('linux'):
        parser.error('The Steam Deck installer requires Linux with a systemd user session.')
    deck = Deck()
    try:
        if args.action == 'install':
            with deck.locked():
                first = not deck.current.exists()
                saved = read_json(deck.settings)
                journal = choose_journals(saved.get('journal_dir')) if first else None
                port = choose_port(saved.get('port', 8766)) if first else None
                autostart = ask_yes('Start EliteLab automatically?') if first else None
                deck.install(journal=journal, autostart=autostart, port=port)
            if first and autostart:
                deck.linger()
            deck.phone(reveal=first)
            print('Open "EliteLab Deck Controls" in the application menu, or run ~/.local/bin/elitelab-deck')
        elif args.action == 'run':
            env = deck.environment()  # Fail closed before starting the LAN listener.
            os.chdir(deck.current)
            os.execve(sys.executable, [sys.executable, '-m', 'elitelab', 'serve', '--no-browser'], env)
        elif args.action == 'menu':
            deck.menu()
        elif args.action == 'phone':
            deck.phone(reveal=True)
        elif args.action == 'uninstall':
            if ask_yes('Remove application, keeping settings and data?', False):
                with deck.locked():
                    deck.uninstall()
        elif args.action == 'logs':
            subprocess.run(['journalctl', '--user', '-u', UNIT, '-n', '80', '--no-pager'], check=True)
        else:
            print(deck.systemctl(args.action, UNIT, '--no-pager', check=args.action != 'status').stdout)
            if args.action in ('start', 'restart'):
                deck.wait_ready()
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError, EOFError, KeyboardInterrupt) as error:
        print(f'EliteLab: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
