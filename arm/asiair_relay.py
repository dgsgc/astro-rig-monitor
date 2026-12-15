"""Optional ASIAIR relay: other tools reach an ASIAIR through the computer running the monitor.

An ASIAIR lets only two client devices connect at once (ports 4400 and 4700). It counts devices
(addresses), not connections, and the ASIAIR app on a phone usually holds one place and the monitor
the other, so a third tool (a solar finder, a plan sender on another computer, a second phone) is
refused with "Exceed the maximum number of connections".

With relay_port (and relay_app_port) set for a rig, the monitor listens on those ports and, for
each tool that connects, opens its own connection to the ASIAIR and passes the bytes both ways,
unchanged. All of them reach the ASIAIR from this one computer, so they share the monitor's place.

The monitor itself still sends nothing to a rig: the relay only carries what the user's own tools
send. Nothing passing through is read, logged or recorded. Only devices on the home network may
connect (private addresses; not Tailscale or the internet), because the ASIAIR's port 4400 takes
mount commands without a password.
"""

import ipaddress
import logging
import socket
import threading
import time
from typing import Callable, Optional, Set

from .source import _keepalive

log = logging.getLogger(__name__)

MAX_CLIENTS = 8          # per relay port
CONNECT_TIMEOUT_S = 10
QUIET_S = 600            # a tool reconnects every ~16 s (the ASIAIR drops silent clients): log
                         # each tool, and each kind of trouble, at most once in this long
TAILSCALE_V4 = ipaddress.ip_network("100.64.0.0/10")
TAILSCALE_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


def allowed(addr: str) -> bool:
    """Home network only: loopback and private LAN addresses; not Tailscale or the internet."""
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return False
    if getattr(ip, "ipv4_mapped", None):
        ip = ip.ipv4_mapped
    if ip in TAILSCALE_V4 or (ip.version == 6 and ip in TAILSCALE_V6):
        return False
    return ip.is_loopback or ip.is_link_local or ip.is_private


class Running:
    """The relays that started, for GET /api/relay: which ASIAIR, and which local port leads to which of its ports."""

    def __init__(self):
        self._lock = threading.Lock()
        self._rigs: dict = {}         # rig id -> {"host": ..., "ports": {asiair port: local port}}
        self._ips: dict = {}          # host name -> (resolved IP, when)

    def add(self, rig_id: str, host: str, asiair_port: int, local_port: int):
        with self._lock:
            r = self._rigs.setdefault(rig_id, {"host": host, "ports": {}})
            r["ports"][asiair_port] = local_port

    def __bool__(self):
        with self._lock:
            return bool(self._rigs)

    def _ip(self, host: str) -> str:
        try:
            ipaddress.ip_address(host)
            return host
        except ValueError:
            pass
        now = time.time()
        cached = self._ips.get(host)
        if cached and now - cached[1] < 300:
            return cached[0]
        try:
            ip = socket.gethostbyname(host)
        except OSError:
            ip = host                      # can't resolve now: give the name as it is
        self._ips[host] = (ip, now)
        return ip

    def listing(self) -> list:
        """[{"rig": "refractor", "asiair": "192.168.1.50", "4400": 14400, "4700": 14700}, ...]"""
        with self._lock:
            rigs = {k: {"host": v["host"], "ports": dict(v["ports"])} for k, v in self._rigs.items()}
        out = []
        for rid, r in rigs.items():
            e = {"rig": rid, "asiair": self._ip(r["host"])}
            e.update({str(a): p for a, p in sorted(r["ports"].items())})
            out.append(e)
        return out


def _pump(src: socket.socket, dst: socket.socket):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        # Either side gone ends the whole relay (and wakes the other direction's recv): the ASIAIR
        # drops a silent client after about 16 s, and the tool should see that as it would directly.
        for s in (src, dst):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


class Relay(threading.Thread):
    """Listens on listen_port and relays each connection to (host, port)."""

    def __init__(self, rig_id: str, label: str, listen_port: int, host: str, port: int,
                 stop: threading.Event, bind: str = "0.0.0.0",
                 on_count: Optional[Callable[[str, Set[str]], None]] = None):
        super().__init__(name=f"relay-{rig_id}-{label}", daemon=True)
        self.rig_id, self.label = rig_id, label
        self.listen_port, self.host, self.port = listen_port, host, port
        self.stop, self.bind, self.on_count = stop, bind, on_count
        self.clients = 0
        self._who: dict = {}          # tool address -> connections open now
        self._said: dict = {}         # log key -> when last logged
        self._lock = threading.Lock()
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((bind, listen_port))      # raises OSError if the port is taken
        self.sock.listen(16)
        self.sock.settimeout(1.0)

    def run(self):
        log.info("[%s] relay for other tools: port %d → %s:%d (home network only)",
                 self.rig_id, self.listen_port, self.host, self.port)
        try:
            while not self.stop.is_set():
                try:
                    client, addr = self.sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    if self.stop.is_set():
                        break
                    continue
                if not allowed(addr[0]):
                    self._say(log.warning, ("refused", addr[0]), "refused %s (home network only)", addr[0])
                    client.close()
                    continue
                with self._lock:
                    full = self.clients >= MAX_CLIENTS
                    if not full:
                        self.clients += 1
                if full:
                    self._say(log.warning, ("full",), "refused %s (already %d connections)", addr[0], MAX_CLIENTS)
                    client.close()
                    continue
                threading.Thread(target=self._serve, args=(client, addr[0]), daemon=True,
                                 name=f"{self.name}-{addr[0]}").start()
        finally:
            self.sock.close()

    def _say(self, level, key, msg, *args):
        """Log, but each key at most once per QUIET_S (else at debug level)."""
        now = time.time()
        with self._lock:
            quiet = now - self._said.get(key, 0) < QUIET_S
            if not quiet:
                self._said[key] = now
        (log.debug if quiet else level)("[%s] relay %d: " + msg, self.rig_id, self.listen_port, *args)

    def _counted(self):
        if self.on_count:
            with self._lock:
                who = {ip for ip, n in self._who.items() if n > 0}
            try:
                self.on_count(self.label, who)
            except Exception:
                log.exception("relay count callback failed")

    def _track(self, who: str, d: int):
        with self._lock:
            self._who[who] = self._who.get(who, 0) + d
            if self._who[who] <= 0:
                del self._who[who]
        self._counted()

    def _serve(self, client: socket.socket, who: str):
        upstream = None
        try:
            try:
                upstream = socket.create_connection((self.host, self.port), timeout=CONNECT_TIMEOUT_S)
            except OSError as e:
                self._say(log.info, ("no answer",), "%s connected, but %s:%d didn't answer (%s)",
                          who, self.host, self.port, e)
                return
            upstream.settimeout(None)
            client.settimeout(None)
            for s in (upstream, client):    # notice a side that went silently dead (an ASIAIR restart)
                _keepalive(s)
            self._say(log.info, ("tool", who), "%s connected", who)
            self._track(who, +1)
            try:
                back = threading.Thread(target=_pump, args=(upstream, client), daemon=True)
                back.start()
                _pump(client, upstream)
                back.join()
            finally:
                self._track(who, -1)
            log.debug("[%s] relay %d: %s done", self.rig_id, self.listen_port, who)
        finally:
            for s in (client, upstream):
                if s is not None:
                    try:
                        s.close()
                    except OSError:
                        pass
            with self._lock:
                self.clients -= 1

    def close(self):
        try:
            self.sock.close()
        except OSError:
            pass
