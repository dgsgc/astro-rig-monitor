"""Announces the monitor's web page on the home network (Bonjour / mDNS, service `_arm._tcp`), so the
iPhone app can find it without typing an address.

Python's standard library has no mDNS, so this runs the system's own tool: `dns-sd` (built into macOS,
and on Windows when Bonjour is installed, e.g. with iTunes) or `avahi-publish-service` (Linux with
Avahi). If neither is there, nothing is announced and the address is typed in as before.
The child process only says "a monitor's web page is here"; it never talks to a rig.
"""

import atexit
import logging
import shutil
import socket
import subprocess
import threading
from typing import List, Optional

from . import __version__

log = logging.getLogger(__name__)

SERVICE = "_arm._tcp"
RESTART_S = 60


def instance_name() -> str:
    host = socket.gethostname().split(".")[0] or "this computer"
    return f"Astro Rig Monitor on {host}"[:63]


def command(port: int, name: str, which=shutil.which, relay: bool = False) -> Optional[List[str]]:
    """The command that announces the service, or None if this computer has no tool for it.
    relay=True adds "relay=1": other tools can reach an ASIAIR through this computer (GET /api/relay)."""
    txt = [f"version={__version__}", "path=/"] + (["relay=1"] if relay else [])
    tool = which("dns-sd")
    if tool:
        return [tool, "-R", name, SERVICE, "local", str(port), *txt]
    tool = which("avahi-publish-service")
    if tool:
        return [tool, name, SERVICE, str(port), *txt]
    return None


class Announcer(threading.Thread):
    """Keeps the announcing tool running while the monitor runs (restarts it if it stops)."""

    def __init__(self, port: int, stop: threading.Event, name: Optional[str] = None, which=shutil.which,
                 relay: bool = False):
        super().__init__(name="bonjour", daemon=True)
        self.cmd = command(port, name or instance_name(), which, relay)
        self.stop = stop
        self.proc: Optional[subprocess.Popen] = None
        atexit.register(self.close)          # don't leave the announcement behind when the monitor exits

    def run(self):
        if not self.cmd:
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

    def close(self):
        p = self.proc
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
