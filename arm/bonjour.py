"""Announces the monitor's web page on the home network (Bonjour / mDNS, service `_arm._tcp`), so the
iPhone app can find it without typing an address.

It runs the system's own tool when there is one: `dns-sd` (built into macOS, and on Windows when Apple's
Bonjour is installed) or `avahi-publish-service` (Linux with Avahi). Otherwise (Windows without Bonjour,
Linux without Avahi) it announces with the `zeroconf` package, a Bonjour responder written in Python
(LGPL-2.1-or-later, shipped unchanged; see THIRD-PARTY-NOTICES.md). In Docker it announces only with
ARM_BONJOUR=1 (host networking), since the container's own address isn't reachable from a phone.
If none of these is there, nothing is announced and the address is typed in as before.
The announcement only says "a monitor's web page is here"; it never talks to a rig.
"""

import atexit
import ipaddress
import logging
import os
import shutil
import socket
import subprocess
import threading
from typing import List, Optional

from . import __version__

log = logging.getLogger(__name__)

SERVICE = "_arm._tcp"
RESTART_S = 60
TTL_S = 120          # zeroconf's listing lifetime (its default is 75 min): a monitor that's killed or
                     # uninstalled without its goodbye drops out of other devices' lists within 2 min


def instance_name() -> str:
    host = socket.gethostname().split(".")[0] or "this computer"
    return f"Astro Rig Monitor on {host}"[:63]


def txt_record(relay: bool = False) -> dict:
    """relay=True adds "relay=1": other tools can reach an ASIAIR through this computer (GET /api/relay)."""
    return {"version": __version__, "path": "/", **({"relay": "1"} if relay else {})}


def command(port: int, name: str, which=shutil.which, relay: bool = False) -> Optional[List[str]]:
    """The command that announces the service, or None if this computer has no tool for it."""
    txt = [f"{k}={v}" for k, v in txt_record(relay).items()]
    tool = which("dns-sd")
    if tool:
        return [tool, "-R", name, SERVICE, "local", str(port), *txt]
    tool = which("avahi-publish-service")
    if tool:
        return [tool, name, SERVICE, str(port), *txt]
    return None


def local_ipv4() -> List[str]:
    """This computer's IPv4 addresses that a phone on the same network could reach."""
    out = []
    try:
        import ifaddr        # comes with zeroconf
        for adapter in ifaddr.get_adapters():
            for ip in adapter.ips:
                if isinstance(ip.ip, str):
                    a = ipaddress.ip_address(ip.ip)
                    if not (a.is_loopback or a.is_link_local) and ip.ip not in out:
                        out.append(ip.ip)
    except Exception:
        pass
    if not out:              # the address the default route uses
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("192.0.2.1", 9))
                out.append(s.getsockname()[0])
        except OSError:
            pass
    return out


def in_docker() -> bool:
    return os.environ.get("ARM_CONTAINER") == "1" or os.path.exists("/.dockerenv")


class ZeroconfAnnouncement:
    """The announcement made with the zeroconf package. Raises ImportError if it isn't installed."""

    def __init__(self, port: int, name: str, relay: bool = False, zeroconf_mod=None, addresses=local_ipv4):
        zc_mod = zeroconf_mod
        if zc_mod is None:
            import zeroconf as zc_mod
        self.mod, self.addresses = zc_mod, addresses
        host = socket.gethostname().split(".")[0] or "astro-rig-monitor"
        self.ips = addresses()
        self.info = zc_mod.ServiceInfo(f"{SERVICE}.local.", f"{name}.{SERVICE}.local.", port=port,
                                       properties=txt_record(relay), server=f"{host}.local.",
                                       parsed_addresses=self.ips, other_ttl=TTL_S, host_ttl=TTL_S)
        self.zc = zc_mod.Zeroconf(ip_version=zc_mod.IPVersion.V4Only)
        self.zc.register_service(self.info, allow_name_change=True)

    def refresh(self):
        """Follow a changed address (DHCP, Wi-Fi to Ethernet)."""
        ips = self.addresses()
        if ips and ips != self.ips:
            self.ips = ips
            self.info.addresses = [socket.inet_aton(i) for i in ips]
            self.zc.update_service(self.info)

    def close(self):
        try:
            self.zc.unregister_service(self.info)
        finally:
            self.zc.close()


class Announcer(threading.Thread):
    """Keeps the announcing tool running while the monitor runs (restarts it if it stops)."""

    def __init__(self, port: int, stop: threading.Event, name: Optional[str] = None, which=shutil.which,
                 relay: bool = False, use_zeroconf: bool = True, zeroconf_mod=None):
        super().__init__(name="bonjour", daemon=True)
        self.port, self.name, self.relay = port, name or instance_name(), relay
        self.cmd = command(port, self.name, which, relay)
        self.use_zeroconf = use_zeroconf and (not in_docker() or os.environ.get("ARM_BONJOUR") == "1")
        self.zeroconf_mod = zeroconf_mod
        self.zc: Optional[ZeroconfAnnouncement] = None
        self.stop = stop
        self.proc: Optional[subprocess.Popen] = None
        atexit.register(self.close)          # don't leave the announcement behind when the monitor exits

    def run(self):
        if not self.cmd:
            if self.use_zeroconf:
                return self._run_zeroconf()
            log.info("web page not announced on the network (no dns-sd or avahi-publish-service)")
            return
        log.info("web page announced on the network as \"%s\" (%s)", self.cmd[2 if "-R" in self.cmd else 1], SERVICE)
        while not self.stop.is_set():
            try:
                self.proc = subprocess.Popen(self.cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                             stdin=subprocess.DEVNULL)
            except OSError as e:
                log.warning("couldn't announce the web page: %s", e)
                return
            while not self.stop.wait(2):
                if self.proc.poll() is not None:
                    break
            if self.stop.is_set():
                break
            log.info("network announcement stopped (code %s); starting it again in %d s",
                     self.proc.returncode, RESTART_S)
            self.stop.wait(RESTART_S)
        self.close()

    def _run_zeroconf(self):
        try:
            self.zc = ZeroconfAnnouncement(self.port, self.name, self.relay, self.zeroconf_mod)
        except ImportError:
            log.info("web page not announced on the network (no dns-sd, avahi-publish-service or zeroconf)")
            return
        except Exception as e:      # no network yet, port 5353 refused...: the page still works by address
            log.warning("couldn't announce the web page: %s", e)
            return
        log.info("web page announced on the network as \"%s\" (%s, %s)", self.name, SERVICE, ", ".join(self.zc.ips))
        while not self.stop.wait(RESTART_S):
            try:
                self.zc.refresh()
            except Exception as e:
                log.debug("network announcement refresh: %s", e)
        self.close()

    def close(self):
        zc, self.zc = self.zc, None
        if zc is not None:
            try:
                zc.close()
            except Exception:
                pass
        p = self.proc
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
