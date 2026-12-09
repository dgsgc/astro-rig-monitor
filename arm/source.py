"""Read-only connection to a rig's guiding event stream (PHD2 / ASIAIR port 4400).

Nothing is ever sent to the rig: the socket is only read. Reconnects back off
from 5 s to 60 s, and each failed socket is closed before the next attempt so
connections don't pile up on the rig.

A rig that restarts doesn't always close the old connection, which then sits silent
for ever. So TCP keepalive is on, and a link with no data for SILENCE_S is quietly
re-opened (without showing the rig as offline unless the new connection fails).

During the day (day_sleep, see monitor.DAY_SUN_ALT) an unarmed ASIAIR rig gets no connection at
all: an ASIAIR only takes a couple of client devices, and daytime tools need the room.

ASIAIR drops every connection that never sends anything about 16 s after it opens,
guiding or not. A drop after a connection that lasted LONG_LIVED_S is that routine reset:
reconnect at once, quietly. To miss nothing during the reconnect, an ASIAIR rig gets
two links (`links` setting) opened half a cycle apart, so one is always listening. Both
hear the same lines, and each line (it carries the rig's own timestamp) is used once.

With app=True the same reader listens to an ASIAIR's app port (app_port, normally 4700)
instead, feeding feed_app_line(). That port is the ASIAIR app's own, unofficial and
undocumented interface: it is only ever read, and a future firmware could change it. Losing
it never makes the rig look offline; guiding alerts still come from port 4400.
"""

import logging
import socket
import threading
import time

from .monitor import RigMonitor

log = logging.getLogger(__name__)

MAX_LINE = 64 * 1024
SILENCE_S = 90      # PHD2 and ASIAIR send nothing while idle, but a fresh connection gets Version
LONG_LIVED_S = 10   # a drop after this long is the rig's routine reset, not trouble


class Silent(OSError):
    pass


class Asleep(OSError):
    pass


def _keepalive(sock: socket.socket):
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    for name, value in (("TCP_KEEPIDLE", 30), ("TCP_KEEPALIVE", 30), ("TCP_KEEPINTVL", 10), ("TCP_KEEPCNT", 3)):
        opt = getattr(socket, name, None)    # names differ between macOS, Linux and Windows
        if opt is not None:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, opt, value)
            except OSError:
                pass


CYCLE_S = 16        # ASIAIR's reset interval; extra links are spread across it
DEDUP_S = 60        # how long a line is remembered for spotting its copy on another link


class RigReader(threading.Thread):
    """Runs `links` staggered connections to one rig and feeds each line to the monitor once."""

    def __init__(self, monitor: RigMonitor, stop: threading.Event, recorder=None, app: bool = False):
        super().__init__(name=f"rig-{monitor.s.id}{'-app' if app else ''}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.rec = recorder            # NightRecorder or None
        self.app = app
        self.port = monitor.s.app_port if app else monitor.s.port
        self.n = max(1, getattr(monitor.s, "links", 1))
        self._lock = threading.Lock()
        self._up = 0                   # links currently connected
        self._opened = [None] * self.n  # when each link's current connection opened
        self._seen = {}                # line text -> time first heard (only with several links)

    def run(self):
        links = [threading.Thread(target=self._link, args=(i,), name=f"{self.name}-{i}", daemon=True)
                 for i in range(self.n)]
        for t in links:
            t.start()
        for t in links:
            t.join()

    # ---------------------------------------------------------------- one link

    def _link(self, i: int):
        s = self.m.s
        if i and self.stop.wait(i * CYCLE_S / self.n):     # stagger across the reset cycle
            return
        tag = f"[{s.id}{' app' if self.app else ''}{'' if self.n == 1 else f'#{i + 1}'}]"
        delay = 5
        quiet = False       # last connection only went silent or was routinely reset
        while not self.stop.is_set():
            if getattr(self.m, "asleep", False):     # daytime sleep: no connection at all
                while getattr(self.m, "asleep", False):
                    if self.stop.wait(5):
                        return
                if i and self.stop.wait(i * CYCLE_S / self.n):   # stagger again on waking
                    return
                delay, quiet = 5, False
                continue
            opened = None
            try:
                with socket.create_connection((s.host, self.port), timeout=10) as sock:
                    sock.settimeout(2)
                    _keepalive(sock)
                    (log.debug if quiet else log.info)("%s connected to %s:%s", tag, s.host, self.port)
                    opened = time.time()
                    with self._lock:
                        self._opened[i] = opened
                    self._changed(+1)
                    delay, quiet = 5, False
                    try:
                        self._read(sock)
                    finally:
                        with self._lock:
                            self._opened[i] = None
                        self._changed(-1)
            except Silent:
                log.debug("%s no data for %d s, reconnecting", tag, SILENCE_S)
                quiet = True
                continue
            except Asleep:
                log.debug("%s daytime sleep: connection closed", tag)
                continue
            except OSError as e:
                if opened is not None and time.time() - opened >= LONG_LIVED_S:
                    log.debug("%s %s after %.0f s, reconnecting", tag, e, time.time() - opened)
                    quiet = True
                    if self.stop.wait(self._spacing_wait(i)):
                        break
                    continue                                   # routine reset: straight back
                log.warning("%s %s:%s %s", tag, s.host, self.port, e)
                quiet = False
            with self._lock:
                if self._up == 0:
                    self._set_link(False, time.time())
            if self.stop.wait(delay):
                break
            delay = min(delay * 2, 60)

    def _spacing_wait(self, i: int) -> float:
        """Seconds to hold off reconnecting so the links stay spread across the reset cycle.

        Links that open together get reset together, leaving a gap. If another link opened
        less than half a spacing ago, wait (it is listening meanwhile) until a full spacing
        after it. With one link, or no other link up, reconnect at once."""
        if self.n == 1:
            return 0.0
        gap = CYCLE_S / self.n
        now = time.time()
        with self._lock:
            recent = [o for j, o in enumerate(self._opened) if j != i and o is not None and now - o < gap / 2]
        return max(0.0, max(recent) + gap - now) if recent else 0.0

    def _changed(self, d: int):
        with self._lock:
            was = self._up
            self._up += d
            if was == 0 and self._up == 1:
                now = time.time()
                self._set_link(True, now)
                if self.rec and not self.app:
                    self.rec.connected(self.m.s.id, now)
            # Going down is left to _link: a routine reset reconnects at once and isn't an outage.

    def _set_link(self, up: bool, now: float):
        (self.m.set_app_link if self.app else self.m.set_link)(up, now)

    def _line(self, text: str):
        now = time.time()
        if self.n > 1:
            with self._lock:
                if text in self._seen:
                    return
                self._seen[text] = now
                if len(self._seen) > 4000:
                    self._seen = {k: v for k, v in self._seen.items() if now - v < DEDUP_S}
        if self.app:
            seen = self.m.app_firmware
            self.m.feed_app_line(text, now)
            if self.m.app_firmware != seen:
                log.info("[%s] ASIAIR app port: firmware %s", self.m.s.id, self.m.app_firmware)
            if self.rec:
                self.rec.app_line(self.m.s.id, text, now)
            return
        self.m.feed_line(text, now)
        if self.rec:
            self.rec.line(self.m.s.id, text, now)

    def _read(self, sock: socket.socket):
        buf = b""
        last_data = time.time()
        while not self.stop.is_set():
            if getattr(self.m, "asleep", False):
                raise Asleep()
            try:
                chunk = sock.recv(4096)
            except socket.timeout:
                if time.time() - last_data > SILENCE_S:
                    raise Silent()
                continue
            last_data = time.time()
            if not chunk:
                raise ConnectionError("rig closed the connection")
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                line = line.strip()
                if line:
                    self._line(line.decode("utf-8", errors="replace"))
            if len(buf) > MAX_LINE:     # no newline in 64 KB: not a line protocol we understand
                log.warning("[%s] discarding %d bytes without a newline", self.m.s.id, len(buf))
                buf = b""
