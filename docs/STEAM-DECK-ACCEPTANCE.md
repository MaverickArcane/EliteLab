# Steam Deck hardware acceptance

Run this checklist together over SSH after the software/CI checks pass. Record
SteamOS version, Deck model, runtime version, storage location and phone/browser
version. Do not put tokens or player data in shared screenshots or logs.

## Install and inspect

Download the tested `EliteLab-<version>-steamdeck-x86_64.tar.gz` and its `.sha256`
file from the PR CI artifact or release. In the download folder:

```sh
sha256sum --check EliteLab-*-steamdeck-x86_64.tar.gz.sha256
tar -xzf EliteLab-<version>-steamdeck-x86_64.tar.gz
cd EliteLab
sh steamdeck.sh
```

Use an interactive SSH terminal or Desktop Mode terminal for the prompts. Choose
the actual journals, port and startup preference. Enable lingering if automatic
startup must survive logout/mode switching. An authorization prompt may require
Desktop Mode. Keep SteamOS read-only protection enabled.

```sh
~/.local/bin/elitelab-deck status
loginctl show-user "$USER" --property=Linger
~/.local/bin/elitelab-deck logs
```

## Record pass/fail with evidence

| Check | Expected result | Result |
| --- | --- | --- |
| Fresh install | Bundled Python works; no root/system package changes | Not run |
| Internal and SD-card journals | Correct folder displayed; journal files unchanged | Not run |
| Phone sign-in | Same Wi-Fi URL works; wrong token rejected | Not run |
| Live game event | A jump/material pickup updates the corresponding phone card | Not run |
| Close terminal and SSH | Service and phone updates continue | Not run |
| Gaming Mode | Updates continue while playing | Not run |
| Switch modes both directions | Service survives or recovers; phone receives current state | Not run |
| Reboot | Enabled service returns without opening a terminal | Not run |
| Suspend/resume, three cycles | Phone marks stale; live updates resume after wake | Not run |
| Phone lock/unlock and Wi-Fi reconnect | Cached values are not presented as live; updates recover | Not run |
| Reset login | Old token and existing phone session fail; new login works | Not run |
| Update with saved plans | Settings, journal choice, token and saved plans survive | Not run |
| Stop, disable startup, reboot | Service stays stopped until explicitly started | Not run |
| Uninstall/reinstall | App/service removed; retained player data and login reused | Not run |
| Desktop controls/clipboard | Menu and URL copy work on SteamOS | Not run |

For a representative play session, record CPU/RSS before and during journal
updates and compare battery drain/game responsiveness with the service stopped.
Do not claim a battery-impact result from a short idle sample.

```sh
systemctl --user show elitelab-steamdeck.service -p MainPID -p ActiveState -p NRestarts
ps -u "$USER" -o pid,pcpu,rss,etime,args
```

If installation is interrupted, rerun `sh steamdeck.sh` from the downloaded
archive or run `~/.local/bin/elitelab-deck recover`. Keep the private recovery
directory until recovery succeeds. Do not manually remove it while investigating.

Plain HTTP is supported only on a trusted LAN. Optional private Tailscale IP
access requires its own check; no public forwarding or Funnel. ChatGPT connection
is separate follow-up work and is not required for this installer's acceptance.
