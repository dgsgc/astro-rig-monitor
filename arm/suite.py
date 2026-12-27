"""Working alongside Astro Session Downloader: each app says what it is and which ASIAIRs it knows, so the
second one set up can offer the first one's rigs. They stay separate apps: nothing is added without the
user, and neither ever changes the other.

Both answer GET /api/suite, read-only, with no passwords, links, folders or location in it:

    {"app": "astro-rig-monitor", "version": "1.0.10", "set_up": true, "page": "/",
     "rigs": [{"id": "refractor", "name": "Refractor", "scope": "", "host": "192.168.1.50", "device": "asiair"}]}

The monitor looks for the downloader only on its own computer, at its usual port, and only while the setup
page is open. Nothing here talks to a rig.
"""

import ipaddress
import json
import re
import socket
import threading
import time
import urllib.request
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import __version__

APP = "astro-rig-monitor"
DOWNLOADER = "astro-session-downloader"
DOWNLOADER_URL = "http://127.0.0.1:8090"
TIMEOUT_S = 1.5
MAX_RIGS = 32
_LOCAL_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.(local|home|lan)", re.I)
_resolved: Dict[str, Tuple[str, float]] = {}


def resolve(host: str) -> str:
    """A host name's IPv4 address (looked up at most every 5 min), or the name itself if it can't be found."""
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    now = time.time()
    hit = _resolved.get(host)
    if hit and now - hit[1] < 300:
        return hit[0]
    try:
        ip = socket.gethostbyname(host)
    except OSError:
        ip = host
    _resolved[host] = (ip, now)
    return ip


def resolve_all(hosts: Iterable[str], wait_s: float = 1.0) -> Dict[str, str]:
    """Each host's address, looked up side by side. A rig that's switched off can take 5 s to not be found, so
    a name still being looked for after wait_s stays a name (the answer is kept for next time)."""
    hosts = set(hosts)
    got: Dict[str, str] = {}
    looking = [threading.Thread(target=lambda h=h: got.__setitem__(h, resolve(h)), daemon=True) for h in hosts]
    for t in looking:
        t.start()
    until = time.monotonic() + wait_s
    for t in looking:
        t.join(max(0.0, until - time.monotonic()))
    return {h: got.get(h, h).lower() for h in hosts}


def about(rigs, set_up: bool) -> dict:
    """The monitor's own answer. ASIAIR rigs only: the downloader can't use the others."""
    return {"app": APP, "version": __version__, "set_up": set_up, "page": "/",
            "rigs": [{"id": r.id, "name": r.name or r.id, "scope": "", "host": r.host, "device": "asiair"}
                     for r in rigs if r.dialect == "asiair" and r.host]}


def asked_by_home_name(host_header: str) -> bool:
    """Was the address asked for a home address or this computer's own name? A web site that points its own
    name at this computer (DNS rebinding) would send that name instead, and gets nothing."""
    name = (host_header or "").strip().lower()
    name = name[1:name.find("]")] if name.startswith("[") else name.rsplit(":", 1)[0]
    if not name:
        return False
    try:
        ip = ipaddress.ip_address(name.split("%")[0])
        return ip.is_private or ip.is_loopback or ip.is_link_local
    except ValueError:
        own = socket.gethostname().lower()
        return name == "localhost" or name in (own, own.split(".")[0]) or bool(_LOCAL_NAME.fullmatch(name))


def _text(v, most: int = 40) -> str:
    return "".join(c for c in v if c.isprintable()).strip()[:most] if isinstance(v, str) else ""


def _host(v) -> str:
    """A home network address, or a name on one; "" for anything else."""
    v = _text(v, 80)
    try:
        ip = ipaddress.ip_address(v)
    except ValueError:
        return v if _LOCAL_NAME.fullmatch(v) else ""
    return v if ip.version == 4 and ip.is_private and not (
        ip.is_loopback or ip.is_link_local or ip.is_unspecified) else ""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _get(url: str):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)
    with opener.open(url, timeout=TIMEOUT_S) as r:
        return json.loads(r.read(100_000))


def find_downloader(get: Callable = _get) -> Optional[dict]:
    """Astro Session Downloader on this computer: {"page", "rigs": [{"host", "name"}]}, or None. An older
    version doesn't answer /api/suite, so it counts as not found."""
    try:
        d = get(DOWNLOADER_URL + "/api/suite")
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("app") != DOWNLOADER:
        return None
    rigs: List[dict] = []
    for r in d["rigs"] if isinstance(d.get("rigs"), list) else []:
        host = _host(r.get("host")) if isinstance(r, dict) and r.get("device") == "asiair" else ""
        if host and host.lower() not in (x["host"].lower() for x in rigs):
            rigs.append({"host": host, "name": _text(r.get("scope")) or _text(r.get("name"))})
    return {"page": DOWNLOADER_URL + "/", "rigs": rigs[:MAX_RIGS]}
