"""Local observations for WSLRoute. No external network traffic or shell output to eval."""
import errno
import ipaddress
import json
import os
from pathlib import Path
import socket
import subprocess
import sys

DEFAULT = {"tun_address": "172.19.0.1/30", "http_port": 29290}
IP = "/usr/sbin/ip"
CONFIG = Path.home() / ".config/wslroute/config.json"


def read_profile(path=CONFIG):
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if not isinstance(data, dict) or set(data) - set(DEFAULT):
        raise ValueError("unknown profile fields")
    profile = {**DEFAULT, **data}
    address = profile["tun_address"]
    if not isinstance(address, str):
        raise ValueError("tun_address must be an IPv4 interface string")
    prefix = address.partition("/")[2]
    if not prefix.isascii() or not prefix.isdecimal():
        raise ValueError("tun_address requires a numeric CIDR prefix")
    addr = ipaddress.IPv4Interface(address)
    port = profile["http_port"]
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("invalid port")
    return addr, port


def ip(*args):
    result = subprocess.run([IP, "-j", "-4", *args], check=True, timeout=0.4,
                            capture_output=True, text=True)
    return json.loads(result.stdout)


def route_kind(tun, query=ip):
    # 'route get' is a kernel lookup. It does not send a packet to that address.
    routes = query("route", "get", "1.1.1.1")
    if not routes or not routes[0].get("dev") or not routes[0].get("prefsrc"):
        return "unknown"
    route = routes[0]
    if route.get("type", "unicast") != "unicast" or route["dev"] == "lo":
        return "unknown"
    if route["prefsrc"] != str(tun.ip):
        return "other"
    if route.get("gateway"):
        return "unknown"
    info = query("addr", "show", "dev", route["dev"])
    if any(a.get("local") == str(tun.ip) and a.get("prefixlen") == tun.network.prefixlen
           for item in info for a in item.get("addr_info", [])):
        return "tun"
    return "unknown"


def loopback(port):
    # Test exactly one user-configured local address, never a range of ports.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.12)
        rc = s.connect_ex(("127.0.0.1", port))
    return "open" if rc == 0 else "closed" if rc == errno.ECONNREFUSED else "unknown"


def choose(kind, listener):
    if kind == "tun":
        return "tun"
    if kind == "other":
        return {"open": "proxy", "closed": "waiting"}.get(listener, "unknown")
    return "unknown"


def observe():
    if "microsoft" not in os.uname().release.lower():
        return "unknown", 0
    tun, port = read_profile()
    kind = route_kind(tun)
    return choose(kind, loopback(port) if kind == "other" else None), port


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["check-config"]:
            addr, port = read_profile()
            print(f"tun_address={addr} http_port={port}")
        else:
            mode, port = observe()
            # The caller accepts only a small set of tokens and a validated port.
            print(mode, port)
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError,
            subprocess.SubprocessError) as exc:
        if sys.argv[1:] == ["check-config"]:
            print(f"Cannot validate {CONFIG} ({type(exc).__name__})", file=sys.stderr)
        else:
            print("unknown 0")
        sys.exit(1)
