# Steam Deck installation and phone dashboard

This installer runs the normal EliteLab server in a systemd user service. It
requires Linux; the Deck release archive includes its tested Python runtime.
Source-only installs can use Python 3.10+ with `ssl` and `sqlite3`. Everything EliteLab
installs is under your home directory. No Debian package, Docker, root shell,
or change to SteamOS read-only protection is needed.

## Fresh install in Desktop Mode

1. Launch Elite Dangerous once so Proton creates its journal folder, then exit
   the game. Connect the Deck and phone to the same trusted Wi-Fi.
2. Download `EliteLab-<version>-steamdeck-x86_64.tar.gz` and its `.sha256` file
   from the [release page](https://github.com/MaverickArcane/EliteLab/releases).
   Verify with `sha256sum --check <archive-name>.sha256`, then extract it in
   Downloads. Until released, use the `EliteLab-steamdeck-x86_64` artifact from
   this PR's successful CI run. Beta 4 does not contain this installer.
3. In Dolphin, open the extracted folder, choose **Open Terminal Here**, and run:

   ```sh
   sh steamdeck.sh
   ```

4. Select a detected journal folder, or paste one. The installer uses the same
   Steam/Proton discovery as Settings, including Steam libraries on SD cards.
   It shows the folder, journal count and newest journal. Missing/unreadable
   folders are rejected; an empty folder requires confirmation. The installer
   never changes your game journals.
5. Accept the dashboard port (8766) or choose another if it is occupied, then
   choose automatic startup. If enabled, the installer also offers user
   **lingering**, so the service manager survives logouts and starts at boot.
   This setting affects all your user services, and SteamOS may request
   authorization. If declined or denied, startup works at login but switching
   modes may briefly interrupt the dashboard. Retry using **Mode-switch
   persistence** in Deck Controls or `loginctl enable-linger` in Desktop Mode.
6. Open one of the printed `http://<Deck-IP>:8766/` addresses on the phone. Use
   the Wi-Fi address if multiple interfaces are listed. Enter the private login
   token in the sign-in form. The URL never contains the token. Browser sessions
   expire after 12 hours and then require another sign-in.
7. Open **EliteLab Deck Controls** from the application menu. **Phone URL/login**
   shows the URL and credential again and offers to copy a URL. Clipboard support
   uses `wl-copy` or `xclip` if installed; otherwise select the URL and press
   Ctrl+Shift+C. Close the terminal and return to Gaming Mode.

In Gaming Mode, start Elite Dangerous and change system or collect a material.
Confirm the corresponding phone card changes and the header's last-journal time
advances. A connected server with an old journal time does not mean the game is
currently writing telemetry.

The server binds to `0.0.0.0` on the selected port on first installation. If
another app uses that port, setup asks for another without stopping that app.
After startup, the existing `/setup/` page can change the port, bind address,
journal folder and data directory without editing a file. Save and Restart
applies the change through the user service. A changed port requires opening the
new URL on the phone.

## Python prerequisite

The recommended Deck archive bundles CPython 3.13.18, Linux x86_64 GNU, from
Astral's `20261124` standalone release. The package builder verifies the pinned
SHA-256 before extraction and preserves upstream runtime licenses. The launcher
prefers this bundled interpreter. Setup copies it into the installed application
version, so the extracted download can be deleted after installation. Upgrades
install their own runtime alongside the new application and roll back together.

Source-only setup probes `python3`, a user-local runtime, then `python`; it requires
Python 3.10+ and the standard-library `ssl` and `sqlite3` modules. It makes no
package-manager changes. If a suitable interpreter is absent, it exits before
installing anything and prints the next step.

For an optional manually managed runtime, download a GIL-enabled CPython 3.13
`x86_64-unknown-linux-gnu-install_only.tar.gz` archive from
[Astral Python Build Standalone releases](https://github.com/astral-sh/python-build-standalone/releases).
Compare its SHA-256 with the digest displayed on that release before extracting.
Use an `install_only` archive, not a full build archive, and keep it in a stable
home-directory location:

```sh
mkdir -p "$HOME/.local/share/elitelab-runtime"
tar -xzf /path/to/downloaded-install_only.tar.gz -C "$HOME/.local/share/elitelab-runtime"
sh steamdeck.sh --python "$HOME/.local/share/elitelab-runtime/python/bin/python3"
```

For a manually selected interpreter, its path is recorded in the installed launcher. Keep that runtime folder
after deleting the extracted EliteLab download. A runtime upgrade uses the same
steps and then reruns `steamdeck.sh --python ...`; settings and saved plans stay
in place. If a SteamOS update removes or changes the system interpreter, rerun
the installer with this home-directory runtime. The installer does not download
or execute a runtime automatically.

## Controls, updates and removal

**EliteLab Deck Controls** is a terminal menu; the terminal is only needed while
managing the app. It includes start, stop, restart, status, recent logs, automatic
startup, journal selection, phone login details, login reset, updates, removal and lingering.
It can also be opened with:

```sh
~/.local/bin/elitelab-deck
~/.local/bin/elitelab-deck status
~/.local/bin/elitelab-deck logs
~/.local/bin/elitelab-deck restart
~/.local/bin/elitelab-deck reset-token
~/.local/bin/elitelab-deck recover
```

Automatic startup enables `elitelab-steamdeck.service` under the user manager's
`default.target`, independent of graphical-session targets. Disabling automatic
startup does not stop the current session; choose Stop separately. Quit EliteLab
in the dashboard also stops the service until Start or the next enabled login/
boot. Failures restart after three seconds; Settings restart exit 75 also
restarts. The device cannot serve the dashboard while asleep. On resume, the
phone reconnects and receives a fresh snapshot. A heartbeat timeout marks a
silent outage as disconnected and warns that displayed values may be stale.

**Reset login** stops the server, generates a new private token and restarts it
if it was running. Existing browser cookies and API credentials then fail.
Stopped services stay stopped. If reset fails, it leaves the server stopped;
resolve the reported filesystem problem before starting it again.

To update, extract a new trusted Deck release and run `sh steamdeck.sh` there, or use
**Update** in Deck Controls and paste that extracted directory. The updater:

- Copies only the release application manifest into a new version directory.
- Stops only its own service after the copy completes, then switches versions.
- Preserves settings, credential, data, startup preference and stopped state.
- Restores the previous application if the new running service fails readiness.
- Records recovery information before changing the live installation. Ctrl+C
  rolls back immediately; after a killed process, rerun setup or choose `recover`.
  The pending record survives restart. Keep it until recovery succeeds.
- Serializes install, removal, service controls, journal changes and token reset.
- Refuses missing/corrupt settings and validates the runtime before stopping the
  existing service. Full-disk errors during staging leave that service running.
- Keeps previous version directories for recovery; it never writes game journals.

To remove, choose **Remove** or run `~/.local/bin/elitelab-deck uninstall`.
Confirming removes the service, application versions, launcher and menu entry.
User data, settings and the credential are retained by default. Reinstalling
reuses them. Their locations are:

| Content | Default location |
| --- | --- |
| Settings and private access token | `~/.config/elitelab-steamdeck/` |
| Saved plans, caches and other player data | `~/.local/share/elitelab-steamdeck/data/` |
| Application versions and instance record | `~/.local/share/elitelab-steamdeck/` |
| User service | `~/.config/systemd/user/elitelab-steamdeck.service` |
| Controls launcher | `~/.local/bin/elitelab-deck` |

If you chose another data folder in Settings, that folder is also left alone.
Back up retained data before manually deleting it. A separately downloaded
runtime is not removed. Lingering is user-wide, so uninstall leaves it unchanged;
use `loginctl disable-linger` only if your other user services do not need it.
This installation has its own settings and data, separate from a source checkout
or Debian installation. Existing users can select their previous data directory
in Settings after stopping the old instance; do not run two writers on it.

## Connection troubleshooting

- **No phone URL:** join Wi-Fi and reopen Phone URL/login. DHCP may change the
  Deck's address after reboot or a network change. `127.0.0.1` on the phone is
  the phone itself, not the Deck.
- **Deck opens it, phone cannot:** check the same Wi-Fi, guest/client isolation,
  VPN routing and any local firewall. Use a trusted network. Only allow this
  port on your trusted network; do not forward it from the internet.
- **Sign-in rejected:** copy the token from local Deck Controls, without spaces.
  The token file is private (directory mode 0700, file mode 0600). It is read at
  each start and never embedded in the unit, launcher, clipboard URL or logs.
  An absent/corrupt/publicly readable token prevents server startup.
  Use **Reset login / revoke sessions** locally to replace a lost or invalid
  credential; it does not require knowing the old token.
- **No updates:** verify the journal folder, newest file, mounted SD card, game
  session and last-journal timestamp. Change folder through Deck Controls or
  `/setup/`. Cached cards during a disconnect are not live telemetry.
- **Service failure:** Status and Logs show the real systemd error. Run setup as
  the normal Deck user in Desktop Mode, not with sudo or inside a container.
- **Mode switching/reboot:** check both Automatic start and Linger in Status.
  Hardware acceptance below remains required; laptop tests cannot establish
  SteamOS session-manager behavior.

Authentication controls access; plain LAN HTTP does not encrypt the token or
dashboard traffic. Use a trusted home Wi-Fi. Optional private Tailscale access
can use the Deck's Tailscale IP in the same URL, over its encrypted tunnel.
Do not expose the server with public forwarding or Tailscale Funnel.

## API, MCP and ChatGPT follow-up

The existing `/api/schema`, `/api/state`, registered HTTP tools,
`python -m elitelab call`, and `python -m elitelab mcp` remain available. HTTP
clients send `Authorization: Bearer <token>`; the MCP stdio proxy uses
`ELITELAB_URL` and `ELITELAB_AUTH_TOKEN` in its private client configuration.
See [API](API.md) and [AI integration](AI.md). Do not put the credential in
shared links, screenshots, shell history or checked-in client configuration.

Opening the phone dashboard over Wi-Fi or Tailscale does not connect ChatGPT to
EliteLab. A separate follow-up must choose a supported ChatGPT app/connector
transport, establish authenticated reachability and consent, then validate live
ship, materials, cargo and location queries. This installer does not claim to
provide that connection.

## Validation record

Laptop automation uses temporary homes, synthetic journals and ephemeral ports.
Run `python3 -m unittest discover -s tests -p test_steamdeck.py -v`,
`node tests/connection.mjs`, and `node tests/steamdeck-browser.mjs`.
Installer tests use a fake user manager and a real installed authenticated server;
they cover updates, rollback, stopped/disabled preservation, removal/reinstall,
private credentials, journal selection, live journal tailing and restart exit 75.
Browser evidence is synthetic, not a physical phone or Steam Deck session.

CI runs the connection/browser tests, a real isolated systemd service test, and
`scripts/smoke_steamdeck.py` against the exact packaged archive. The archive
check exercises bundled Python without system Python on PATH, real installation,
update, failed-release rollback, credential/session revocation, deletion of the
extracted download, restart and data retention. Fault tests cover Ctrl+C, a killed
installer, injected disk-write failures, corrupt settings and concurrent controls.
These checks do not simulate physical power loss or filesystem corruption.

Use the [SSH hardware acceptance checklist](STEAM-DECK-ACCEPTANCE.md) to record
the remaining Deck/phone checks with platform versions and evidence.

Actual Steam Deck acceptance remains **not run**:

- Fresh install on stock SteamOS with its available Python or the documented runtime.
- SD-card journals and first live journal update in Elite Dangerous.
- Background startup in Gaming Mode with all terminals closed.
- Desktop/Gaming transitions, reboot and automatic startup.
- Suspend/resume with a phone left open; stale indication and fresh reconnection.
- Phone sign-in and URL copy in the SteamOS desktop environment.
- Update and removal with a saved player plan.

Design references: [Valve's Steam Deck FAQ](https://partner.steamgames.com/doc/steamhardware/steamdeck/faq),
[systemd user targets](https://www.freedesktop.org/software/systemd/man/latest/systemd.special.html),
[loginctl lingering](https://www.freedesktop.org/software/systemd/man/latest/loginctl.html),
and [Python standalone archives](https://docs.astral.sh/python-build-standalone/distributions/).
