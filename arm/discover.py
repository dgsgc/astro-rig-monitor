"""Find rigs on the home network for the setup page ("Find my rigs").

Two ways, gentlest first:
1. Listen for Bonjour announcements. Every ASIAIR announces its file sharing (`_smb._tcp`) under a
   name starting "ASIAIR", so it's found without connecting to it at all. (An ASIAIR lets in only
   its own app and one other device, so knocking on it is best avoided.)
2. Briefly try the guiding port (4400) on every other address of the home network (a /24 around
   this computer's own address). Nothing is ever sent: a connection that opens is read for a moment
   and closed. An ASIAIR says "ASI AIR guider", PHD2 says "PHDVersion" (and its computer's name); an
   ASIAIR whose outside place is taken says "Exceed the maximum number of connections". Anything
   else is not a rig and is left out.

Rigs already in the settings aren't knocked on (the monitor is connected to those already); they're
listed from the settings, marked "known", so starting again can offer them too.
"""

import ipaddress
import json
import logging
import socket
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Dict, Iterable, List, Optional

log = logging.getLogger(__name__)

PORT = 4400
CONNECT_S = 0.5          # a home network answers in a few ms; this is generous
READ_S = 2.0             # ASIAIR and PHD2 both say who they are as soon as a client connects
BROWSE_S = 3.0
WORKERS = 64
MAX_SUBNETS = 4


def subnets(addresses: Iterable[str]) -> List[ipaddress.IPv4Network]:
    """The /24 around each private IPv4 address of this computer (home networks are almost always /24)."""
    out: List[ipaddress.IPv4Network] = []
    for a in addresses:
        try:
            ip = ipaddress.IPv4Address(a)
        except ValueError:
            continue
        if not ip.is_private or ip.is_loopback or ip.is_link_local:
            continue
        net = ipaddress.IPv4Network(f"{a}/24", strict=False)
        if net not in out:
            out.append(net)
    return out[:MAX_SUBNETS]


def classify(text: str) -> Optional[Dict]:
    """What the first lines from port 4400 say about the device, or None if it isn't a rig."""
    if "Exceed the maximum number of connections" in text:
        return {"dialect": "asiair", "busy": True}
    for line in text.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("Event") != "Version":
            continue
        if "ASI AIR" in str(e.get("name", "")):
            return {"dialect": "asiair", "busy": False}
        if "PHDVersion" in e:
            return {"dialect": "phd2", "busy": False, "version": f"PHD2 {e.get('PHDVersion')}",
                    "computer": str(e.get("Host") or "")[:40]}
    return None


def knock(host: str, port: int = PORT, connect_s: float = CONNECT_S, read_s: float = READ_S) -> Optional[Dict]:
    """Open port 4400 on one address, read what it says for a moment, close. Sends nothing."""
    try:
        sock = socket.create_connection((host, port), timeout=connect_s)
    except OSError as e:
        if getattr(e, "errno", None) == 65:      # macOS: no Local Network permission (yet)
            return {"blocked": True}
        return None
    text, end = b"", time.time() + read_s
    try:
        sock.settimeout(0.3)
        while time.time() < end and len(text) < 8192:
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                if b"\n" in text:
                    break                         # it has said its piece
                continue
            if not chunk:
                break
            text += chunk
    except OSError:
        pass
    finally:
        sock.close()
    return classify(text.decode("utf-8", "replace"))


def browse_asiairs(seconds: float = BROWSE_S, zeroconf_mod=None) -> Dict[str, str]:
    """{address: announced name} for every ASIAIR announcing its file sharing. Empty without zeroconf."""
    try:
        zc_mod = zeroconf_mod or __import__("zeroconf")
    except ImportError:
        return {}
    kind = "_smb._tcp.local."
    names: List[str] = []

    class Listener:
        def add_service(self, zc, type_, name):
            names.append(name)

        def update_service(self, zc, type_, name):
            pass

        def remove_service(self, zc, type_, name):
            pass

    found: Dict[str, str] = {}
    try:
        zc = zc_mod.Zeroconf()
    except Exception as e:
        log.info("Find my rigs: no Bonjour (%s)", e)
        return {}
    try:
        zc_mod.ServiceBrowser(zc, kind, Listener())
        time.sleep(seconds)
        for name in names:
            short = name[: -len(kind) - 1] if name.endswith("." + kind) else name
            if not short.lower().startswith("asiair"):
                continue
            info = zc.get_service_info(kind, name, timeout=1500)
            for a in (info.parsed_addresses() if info else []):
                if ":" not in a:
                    found.setdefault(a, short)
    except Exception as e:
        log.info("Find my rigs: Bonjour browse failed (%s)", e)
    finally:
        zc.close()
    return found


def find_rigs(known: Iterable[Dict] = (), addresses: Optional[Callable[[], List[str]]] = None,
              browse: Callable[[], Dict[str, str]] = browse_asiairs, knock_fn: Callable = knock,
              docker: Optional[bool] = None) -> Dict:
    """Rigs on the home network: {"rigs": [...], "note": str or None}. Each rig is
    {"host", "dialect", "busy", "how": "bonjour"|"port"|"settings", "label", "name", "known"}.
    known: rigs in the settings now, as {"host", "dialect", "name"}."""
    from .bonjour import in_docker, local_ipv4
    import os
    if docker is None:
        docker = in_docker() and os.environ.get("ARM_BONJOUR") != "1"
    if docker:
        return {"rigs": [], "note": "In Docker the monitor can't see your home network (unless the container "
                                    "uses host networking). Enter each rig's address instead."}
    mine = (addresses or local_ipv4)()
    known = [k for k in known if k.get("host")]
    rigs: List[Dict] = [{"host": k["host"], "dialect": k.get("dialect") or "asiair", "busy": False,
                         "how": "settings", "label": f"{k.get('name') or k['host']} ({k['host']})",
                         "name": k.get("name") or "", "known": True}
                        for k in known if k.get("dialect") in ("asiair", "phd2")]
    known_hosts = {k["host"].strip().lower() for k in known}

    for host, name in sorted(browse().items(), key=lambda kv: ipaddress.IPv4Address(kv[0])):
        if host.lower() in known_hosts:
            continue
        rigs.append({"host": host, "dialect": "asiair", "busy": False, "how": "bonjour", "known": False,
                     "label": f"ASIAIR at {host}", "name": "" if name.upper() == "ASIAIR" else name})

    skip = known_hosts | {r["host"] for r in rigs} | set(mine)
    targets = [str(ip) for net in subnets(mine) for ip in net.hosts() if str(ip) not in skip]
    if not known_hosts & ({"127.0.0.1", "localhost"} | set(mine)):
        targets.insert(0, "127.0.0.1")       # PHD2 on this computer (a N.I.N.A. PC running the monitor too)
    blocked = 0
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for host, got in zip(targets, pool.map(knock_fn, targets)):
            if not got:
                continue
            if got.get("blocked"):
                blocked += 1
                continue
            label = (("ASIAIR" if got["dialect"] == "asiair" else got.get("version") or "PHD2")
                     + (" on this computer" if host == "127.0.0.1" else f" at {host}"))
            if got.get("computer"):
                label += f" ({got['computer']})"
            rigs.append({"host": host, "dialect": got["dialect"], "busy": got["busy"], "how": "port",
                         "label": label, "name": got.get("computer", ""), "known": False})

    note = None
    new = [r for r in rigs if not r["known"]]
    if blocked and not new and sys.platform == "darwin":
        note = ("macOS didn't let the monitor look at your network. If it asked whether Astro Rig Monitor may find "
                "devices on your local network, click Allow and try again (or turn it on in System Settings → "
                "Privacy & Security → Local Network).")
    elif not targets and not new:
        note = "This computer doesn't seem to be on a home network."
    log.info("Find my rigs: %d new (%d addresses tried)", len(new), len(targets))
    return {"rigs": rigs, "note": note}
