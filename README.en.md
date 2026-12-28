# WSLRoute

[![CI](https://github.com/ZichenYang-glitch/wslroute/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/ZichenYang-glitch/wslroute/actions/workflows/ci.yml) · [MIT](LICENSE)

**Switch between a Windows HTTP proxy and a TUN interface without reopening your WSL Bash terminal.**

[简体中文](README.md) · [Design notes in Chinese](DESIGN.md)

A long-lived terminal can keep pointing to a proxy that Windows has already turned off. WSLRoute checks the active IPv4 route and one configured loopback port, then updates proxy variables for the next command. This includes clients launched from an integrated VS Code terminal.

The user installation runs without sudo or a background service. It does not change Windows settings, intercept traffic or require a list of client applications.

## Quick start

Tested with Windows 11, WSL 2 mirrored networking, Ubuntu 24.04, Bash 5.2, Python 3.12 and iproute2. The defaults match Aurora Slim. If your client uses a different TUN address or HTTP port, adjust the [profile](#profile) before installing.

Run these commands as your regular WSL user. If you prefer a [source archive](https://github.com/ZichenYang-glitch/wslroute/archive/refs/heads/main.zip), run the installer from its extracted directory.

```bash
wslinfo --networking-mode    # expected: mirrored
git clone https://github.com/ZichenYang-glitch/wslroute.git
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

The routing logic uses the interface address and HTTP port. Another proxy client can work if it meets both conditions.

- WSL can reach an HTTP or HTTP-capable mixed proxy at `127.0.0.1`. SOCKS-only ports do not work.
- In TUN mode, `ip -4 route get 1.1.1.1` reports a source address on the TUN interface without a `via` gateway. Check its prefix with `ip -4 addr show`. Split routing may choose a different interface for other destinations.

The optional `~/.config/wslroute/config.json` overrides these defaults for the WSL user only.

```json
{
  "tun_address": "172.19.0.1/30",
  "http_port": 29290
}
```

Use the TUN interface IPv4 address with a numeric CIDR prefix and an integer port from 1 to 65535. The HTTP endpoint is restricted to 127.0.0.1. Clear old manual entries before changing the port and open a fresh shell afterwards.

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
- **Background launchers.** A daemon can keep an old environment even after your shell refreshes. The optional [Multica example](examples/multica/) checks the route when the daemon starts each new Codex process.

## Windows diagnostics

Run the following commands from the repository in a PowerShell session that permits the script. The first two only inspect Windows and work without Codex. The second shows how to supply your own HTTP port, adapter alias and process name without the `.exe` suffix.

```powershell
.\Check-Aurora.ps1 -ModeOnly
.\Check-Aurora.ps1 -ModeOnly -ProxyPort 7890 -TunAlias 'OtherTun' -ProxyProcessName 'ExampleClient'
.\Check-Aurora.ps1 -Distro Ubuntu-24.04
```

The script checks a single loopback proxy setting, the port owner and an IPv4 default route for the selected adapter. Its parameters are independent of the WSL profile. Both modes enabled yield `conflict`. A missing or unexpected listener yields `waiting`. PAC, per-protocol settings and split default routes are outside this check.

The third command requires Windows and WSL Codex with `doctor --network-only` support. It contacts the service only in `proxy` or `tun` mode. Inspect both HTTP and WebSocket results, even when the exit code is zero.

## Tests and rollback

Run the offline suite as a regular user in WSL or Ubuntu. It uses temporary home directories, real Bash terminals, loopback sockets and simulated routes.

```bash
python3 -IS test_wslroute.py
```

For Windows tests, run `.\tests\test-windows.ps1`. [CI](https://github.com/ZichenYang-glitch/wslroute/actions/workflows/ci.yml) covers Ubuntu 22.04 and 24.04, Windows PowerShell 5.1 and PowerShell 7. Its Windows fixtures simulate settings, listeners and routes. Real WSL mirrored networking, upstream proxies and TLS still need a host-level check.

The installer backs up `~/.bashrc` in `~/.local/state/wslroute/`. Keep these backups private. It installs files under `~/.local/share/wslroute/` with a command link in `~/.local/bin/`. To uninstall or upgrade, run `wslroute uninstall` and open a new shell. If Bash cannot load your profile, start `/bin/bash --noprofile --norc` and run `"$HOME/.local/bin/wslroute" uninstall`.

## Contributing and license

See the [contributing guide](CONTRIBUTING.md) for test and reporting instructions. WSLRoute is available under the [MIT License](LICENSE).
