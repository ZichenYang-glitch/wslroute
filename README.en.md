# WSLRoute

**Switch between a Windows HTTP proxy and a TUN interface without reopening your WSL Bash terminal.**

[简体中文](README.md) · [Design notes in Chinese](DESIGN.md)

A long-lived terminal can keep pointing to a proxy that Windows has already turned off. WSLRoute checks the active IPv4 route and one configured loopback port, then updates proxy variables for the next command. This includes clients launched from an integrated VS Code terminal.

The user installation runs without sudo or a background service. It does not change Windows settings, intercept traffic or require a list of client applications.

## Quick start

Tested with Windows 11, WSL 2 mirrored networking, Ubuntu 24.04, Bash 5.2, Python 3.12 and iproute2. The defaults match Aurora Slim. If your client uses a different TUN address or HTTP port, adjust the [profile](#profile) before installing.

Run these commands as your regular WSL user. The clone command requires repository access and GitHub SSH authentication. If you downloaded a source archive, use its extracted directory instead.

```bash
wslinfo --networking-mode    # expected: mirrored
git clone git@github.com:ZichenYang-glitch/wslroute.git
cd wslroute
python3 -IS manage.py install --dry-run
python3 -IS manage.py install
```

Open a **new Bash terminal** once to load the hook. After that, keep the terminal open when switching modes.

```console
$ wslroute status
mode=proxy  environment=proxy  hook=preexec  paused=0
configured_endpoint=http://127.0.0.1:29290  matched_http_vars=4/4

$ # Switch to TUN in Windows and wait for the route to appear.
$ wslroute status
mode=tun  environment=none  hook=preexec  paused=0
configured_endpoint=http://127.0.0.1:29290  matched_http_vars=0/4
```

The configured endpoint stays visible even in TUN mode. The variable count tells you how many of the four HTTP and HTTPS variables point to it.

## Commands

| Command | What it does |
| --- | --- |
| `wslroute status` | Show route mode, current environment, hook and pause state |
| `wslroute doctor` | Inspect local routes, DNS and optional services without sending a model request |
| `wslroute refresh` | Force an immediate check in the current Bash session |
| `wslroute pause` | Freeze the current variables so you can set them manually |
| `wslroute resume` | Re-enable automatic updates and refresh |
| `wslroute run -- agy models` | Select an environment for one command, including from scripts |
| `wslroute uninstall` | Remove the user installation and restore the previous managed Bash section |

Scripts can use `"$HOME/.local/bin/wslroute" run -- COMMAND ARG...`. Commands that update the parent shell require the interactive hook.

## Profile

An optional `~/.config/wslroute/config.json` overrides the user-layer defaults.

```json
{
  "tun_address": "172.19.0.1/30",
  "http_port": 29290
}
```

Use the actual address and prefix of the TUN interface. The HTTP endpoint is restricted to 127.0.0.1. Clear old manual entries before changing the port and open a fresh shell afterwards.

| Detected mode | Behavior |
| --- | --- |
| `tun` | The selected on-link route and interface address match the configured TUN. Remove only the matching HTTP and HTTPS proxy variables. |
| `proxy` | A different route is selected and the configured local port accepts TCP connections. Set upper- and lowercase HTTP and HTTPS proxy variables. |
| `waiting` | The port refused the connection. Preserve the current environment and retry on a later check. |
| `unknown` | Route or profile detection was inconclusive. Preserve existing variables. |

Custom proxy settings take precedence. WSLRoute preserves nonmatching values and existing bypass lists. A manual setting pointing to the same managed endpoint is indistinguishable from an automatic one. Use `wslroute pause` before taking manual control.

## Limits and troubleshooting

- **Trust the port only on a trusted machine.** A successful local TCP connection does not establish who owns the listener, whether the Windows proxy toggle is on, or whether its upstream works. WSLRoute is not a kill switch. Clients may connect directly if there is no proxy during a transition.
- **Existing processes keep their environment.** Restart a running agent or extension host if it retained the previous route. Applications with independent network settings may ignore proxy variables. In managed proxy mode, ordinary Codex CLI sessions use `--no-daemon` to avoid a stale background server.
- **Hook behavior.** With `hook=preexec`, detection runs before the first command after each prompt. In `hook=prompt` fallback mode, press Enter after an idle switch or use `wslroute refresh`. A route table change invalidates the short cache. A port-only change can take up to three seconds to be noticed at the next command.
- **Optional system services.** [optional-systemd](optional-systemd/) contains fixed-profile Aurora Slim examples. The user installer never enables or removes them. Review their hardcoded addresses before use. The DNS service affects a WSL-generated file that multiple distributions can share.
- **Windows diagnostics.** With Windows Codex and the default Aurora profile, run `& .\Check-Aurora.ps1 -Distro Ubuntu-24.04` from Windows PowerShell in the project directory. This performs network checks in Windows and WSL. Inspect both the HTTP and WebSocket rows.

## Tests and rollback

Run the offline suite as a regular WSL user in the source tree.

```bash
python3 -IS test_wslroute.py
```

The installer backs up `~/.bashrc` in `~/.local/state/wslroute/`. Keep these backups private. It installs files under `~/.local/share/wslroute/` with a command link in `~/.local/bin/`. To uninstall or upgrade, run `wslroute uninstall` and open a new shell. If Bash cannot load your profile, start `/bin/bash --noprofile --norc` and run `"$HOME/.local/bin/wslroute" uninstall`.
