"""Finds Automatic Dew Controller (ADC) boxes on the home network and links each to its rig.

Boxes with firmware 2.12 and later announce themselves over Bonjour (_http._tcp with TXT adc=<fw>).
The monitor listens for that all the time, and asks once when it starts, so either can be switched on
first. A box that turns up is asked for its status page (GET /api/status, the only thing ever sent to
it) to learn its name. Then, in this order:

1. A box that a rig's `dew_url` names belongs to that rig. `dew_url` always wins.
2. A box someone picked a rig for on the web page stays with that rig, or stays dismissed.
3. A box named after one rig (its id or name, "adc-"/"dew-" in front or not) is linked to it.
4. Two boxes with the same name and no `id` can't be told apart: the page asks for one to be renamed.
5. Anything else, or two that fit, is a question on the web page: "which rig is it on?"

Picks are kept in `dew-boxes.json` beside the settings file. A box is remembered by the `id` in its
status if it has one, else by its name (so without an `id`, a renamed box is asked about again).
`dew_find = false` turns this off for a rig. Needs the zeroconf package (in the Mac and Windows apps
and the Docker image); networks that block Bonjour need `dew_url`.
"""

import ipaddress
import json
import logging
import os
import queue
import threading
import time
from typing import Callable, Dict, List, Optional
from urllib.parse import urlsplit

from .dew import AUTO, dew_urls, get_found

log = logging.getLogger("arm.dewboxes")

FILE = "dew-boxes.json"
KIND = "_http._tcp.local."
NETWORK_CHECK_S = 60.0      # listen again on a changed network (Wi-Fi to Ethernet, no network at boot)
CHECK_AGAIN_S = 60.0        # look up a box that stopped answering at most this often
SLOW_AGAIN_S = 600.0        # ...then this often, for as long as it's announced
READ_TRIES = 4              # a box announces itself a moment before its web page answers
MAX_BOXES = 20


def boxes_path(config_path: str) -> str:
    return os.path.join(os.path.dirname(os.path.abspath(config_path)), FILE)


def name_keys(name: str) -> set:
    n = (name or "").strip().lower()
    keys = {n}
    for prefix in ("adc-", "dew-", "adc_", "dew_"):
        if n.startswith(prefix):
            keys.add(n[len(prefix):])
    return {k for k in keys if k}


def _identity(status: dict):
    """(name, id) from a box's status."""
    name = str(status.get("name") or "").strip()[:40]
    bid = status.get("id")
    return name, (str(bid).strip().lower()[:64] if isinstance(bid, (str, int)) and not isinstance(bid, bool) else "")


class Box:
    def __init__(self, name: str, bid: str, url: str, service: str = "", host: str = ""):
        self.name, self.id, self.url = name, bid, url
        self.service = service                      # its Bonjour name
        self.host = host.rstrip(".").lower()        # e.g. "adc-rc8.local"
        self.online = True                          # still announced

    @property
    def key(self) -> str:
        return self.id or self.name.lower()

    def same(self, status: dict) -> bool:
        """Is this status from this box (and does it still have the name we know)?"""
        name, bid = _identity(status)
        return name.lower() == self.name.lower() and bid == self.id


class DewBoxes:
    """Which boxes there are and which rig each is on. rigs: the RigSettings, in screen order."""

    def __init__(self, rigs, path: Optional[str] = None, on_change: Optional[Callable[[dict], None]] = None):
        self.lock = threading.RLock()
        self.rigs = list(rigs)
        self.path = path
        self.on_change = on_change
        self.boxes: Dict[str, Box] = {}
        self.picks: List[dict] = []                 # {"name", "id", "rig": rig id or None (dismissed)}
        self.twins: Dict[str, Dict[str, str]] = {}  # key -> {Bonjour name: URL} of boxes that share a name
        self.claims: Dict[str, set] = {}            # rig id -> keys of the box its dew_url reached
        self.owner: Dict[str, tuple] = {}           # box key -> (how, rig id or None)
        self.wakers: Dict[str, Callable] = {}
        self.finder = None                          # set by Finder, to look a box up again
        # Rigs that can be given a box: no dew_url (and not turned off), or "auto" in it.
        self.open = [r.id for r in self.rigs
                     if (AUTO in dew_urls(r.dew_url) if r.dew_url else r.dew_find)]
        self.hosts = {r.id: {(urlsplit(u).hostname or "").lower() for u in dew_urls(r.dew_url) if u != AUTO}
                      for r in self.rigs}
        self._sent = None
        self._load()

    # --- picks, kept across restarts ----------------------------------------------------------

    def _load(self):
        if not self.path:
            return
        try:
            with open(self.path, encoding="utf-8") as f:
                items = json.load(f)["boxes"]
            self.picks = [{"name": str(p.get("name") or ""), "id": str(p.get("id") or ""),
                           "rig": p["rig"] if isinstance(p.get("rig"), str) else None}
                          for p in items if isinstance(p, dict) and (p.get("name") or p.get("id"))]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            log.warning("couldn't read %s: %s", self.path, e)

    def _save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"v": 1, "boxes": self.picks}, f, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            log.warning("couldn't save %s: %s", self.path, e)

    def _pick_for(self, box: Box) -> Optional[dict]:
        if box.id:
            for p in self.picks:
                if p["id"] == box.id:
                    return p
        for p in self.picks:
            if p["name"].lower() == box.name.lower() and not (p["id"] and box.id):
                return p
        return None

    # --- boxes coming and going (Finder) ------------------------------------------------------

    def twin_of(self, status: dict, url: str, service: str) -> Optional[Box]:
        """The box already known by this one's name at another address, if there is one: perhaps a second
        box, perhaps the same one moved. (Finder asks the old address to tell.)"""
        name, bid = _identity(status)
        with self.lock:
            old = self.boxes.get(bid or name.lower())
            if old and not old.id and old.online and old.url != url and old.service != service:
                return old
        return None

    def seen(self, status: dict, url: str, service: str = "", host: str = "", twin: Optional[Box] = None):
        name, bid = _identity(status)
        if not name:
            return
        box = Box(name, bid, url, service, host)
        with self.lock:
            self._drop_twin(service, but=box.key)
            if twin:
                self.twins.setdefault(box.key, {twin.service: twin.url})[service] = url
            elif service in self.twins.get(box.key, {}):
                self.twins[box.key][service] = url
            if box.key not in self.boxes:
                if len(self.boxes) >= MAX_BOXES:
                    return
                log.info("dew box on the network: %s (%s)", name, urlsplit(url).hostname)
            for k, b in list(self.boxes.items()):   # renamed, or its address passed to another box
                if k != box.key and (b.url == url or (service and b.service == service)):
                    del self.boxes[k]
            self.boxes[box.key] = box
            p = self._pick_for(box)
            if p and (p["name"], p["id"]) != (name, bid or p["id"]):
                p["name"], p["id"] = name, bid or p["id"]      # renamed, or its firmware now gives an id
                self._save()
            self._assign()

    def gone(self, service: str):
        with self.lock:
            for b in self.boxes.values():
                if b.service == service:
                    b.online = False
            self._drop_twin(service)
            self._assign()

    def all_gone(self):
        """Listening starts again on another network: only boxes heard there count as here."""
        with self.lock:
            self.twins.clear()
            for b in self.boxes.values():
                b.online = False
            self._assign()

    def _drop_twin(self, service: str, but: str = ""):
        """A box of a same-named pair left or was renamed: the other has the name to itself again."""
        for key, pair in list(self.twins.items()):
            if key != but and pair.pop(service, None) and len(pair) < 2:
                del self.twins[key]
                old = self.boxes.get(key)
                for svc, url in pair.items():
                    if old:
                        self.boxes[key] = Box(old.name, old.id, url, svc)

    def claim(self, rig_id: str, status: dict):
        """A rig's own dew_url reached this box."""
        name, bid = _identity(status)
        key = bid or name.lower()
        with self.lock:
            if key and self.claims.get(rig_id) != {key}:
                self.claims[rig_id] = {key}
                self._assign()

    # --- which rig ----------------------------------------------------------------------------

    def _in_settings(self, box: Box, rigs) -> Optional[str]:
        ip = urlsplit(box.url).hostname
        names = {ip, box.host, box.name.lower() + ".local"}
        for rid in rigs:
            if self.hosts[rid] & names or box.key in self.claims.get(rid, ()):
                return rid
        return None

    def _pick_stands(self, pick: dict, owner: Dict[str, tuple]) -> bool:
        """Not if its box is here and turned out to be another rig's (dew_url), or one of a same-named pair."""
        for key, b in self.boxes.items():
            if self._pick_for(b) is pick:
                return owner.get(key) == ("picked", pick["rig"])
        return True

    def _assign(self):
        """Work out every box's rig again. Call with the lock held."""
        fixed = [r.id for r in self.rigs if r.dew_url and r.id not in self.open]
        owner, left = {}, []
        for key, b in self.boxes.items():
            rid = self._in_settings(b, fixed)
            p = None if rid else self._pick_for(b)
            if rid:
                owner[key] = ("settings", rid)
            elif key in self.twins:
                owner[key] = ("twin", None)
            elif p and p["rig"] is None:
                owner[key] = ("dismissed", None)
            elif p and p["rig"] in self.open:
                owner[key] = ("picked", p["rig"])
            else:
                left.append(b)
        # Rigs with a picked box are taken, whether or not that box is switched on now.
        taken = {p["rig"] for p in self.picks if p["rig"] and self._pick_stands(p, owner)}
        fits = {b.key: [r.id for r in self.rigs if name_keys(b.name) & (name_keys(r.id) | name_keys(r.name))]
                for b in left}
        for b in left:
            rids = fits[b.key]
            rid = rids[0] if len(rids) == 1 else None
            if rid in fixed:
                owner[b.key] = ("settings", rid)       # named after a rig whose dew_url says where to look
            elif rid in self.open and rid not in taken and sum(rid in f for f in fits.values()) == 1:
                owner[b.key] = ("name", rid)
            else:
                rid = self._in_settings(b, self.open)  # the address after "auto" in a list
                owner[b.key] = ("settings", rid) if rid else ("ask", None)
        before, self.owner = self.owner, owner
        for key, (how, rid) in owner.items():
            if before.get(key) != (how, rid):
                name = self.boxes[key].name
                if how == "name":
                    log.info("[%s] dew box %s linked by its name", rid, name)
                elif how == "ask" and self.open:
                    log.info("dew box %s: no clear match to a rig, asking on the web page", name)
        for wake in self.wakers.values():
            wake()
        self._tell()

    def listing(self) -> dict:
        """For the web page: every box, how it was linked, and the rigs it could go on."""
        with self.lock:
            boxes = []
            for key, b in sorted(self.boxes.items(), key=lambda kv: kv[1].name.lower()):
                how, rid = self.owner.get(key, ("ask", None))
                boxes.append({"key": key, "name": b.name, "online": b.online, "how": how, "rig": rid})
            # Picked, but not heard since the monitor started: still listed, so it can be changed.
            for p in self.picks:
                if not any(self._pick_for(b) is p for b in self.boxes.values()):
                    ok = p["rig"] is None or p["rig"] in self.open
                    boxes.append({"key": p["id"] or p["name"].lower(), "name": p["name"], "online": False,
                                  "how": ("picked" if p["rig"] else "dismissed") if ok else "ask",
                                  "rig": p["rig"] if ok else None})
            return {"boxes": boxes, "rigs": list(self.open)}

    def attach(self, on_change: Callable[[dict], None]):
        """Send the listing here now (boxes remembered from before too) and whenever it changes."""
        with self.lock:
            self.on_change, self._sent = on_change, None
            self._tell()

    def _tell(self):
        if not self.on_change:
            return
        d = self.listing()
        if d != self._sent:
            self._sent = d
            self.on_change(d)

    def pick(self, key: str, rig: Optional[str]) -> bool:
        """From the web page. rig: a rig's id, None for "not on a rig", or "" to forget the pick
        (then its name decides, or it's asked about again). False if there's no such box or rig."""
        with self.lock:
            box = self.boxes.get(key)
            old = self._pick_for(box) if box else next(
                (p for p in self.picks if key and key in (p["id"], p["name"].lower())), None)
            if not box and not old:
                return False
            if rig and rig not in self.open:
                return False
            if box and self.owner.get(key, ("",))[0] in ("settings", "twin"):
                return False                        # dew_url wins, change it there; or two boxes: which?
            name, bid = (box.name, box.id) if box else (old["name"], old["id"])
            self.picks = [p for p in self.picks if p is not old and not (rig and p["rig"] == rig)]
            if rig != "":
                self.picks.append({"name": name, "id": bid, "rig": rig})
            log.info("dew box %s: %s", name, f"on {rig}" if rig else "not on a rig" if rig is None else "pick removed")
            self._save()
            self._assign()
            return True

    # --- for a rig's DewReader ----------------------------------------------------------------

    def listen(self, rig_id: str, wake: Callable):
        with self.lock:
            self.wakers[rig_id] = wake

    def box_for(self, rig_id: str) -> Optional[Box]:
        with self.lock:
            for key, (how, rid) in self.owner.items():
                if rid == rig_id and how in ("picked", "name"):
                    return self.boxes.get(key)
        return None

    def link_of(self, rig_id: str) -> Optional[str]:
        """Which box is on this rig (its key), heard yet or not; None if none is."""
        with self.lock:
            box = self.box_for(rig_id)
            if box:
                return box.key
            for p in self.picks:
                if p["rig"] == rig_id and rig_id in self.open and self._pick_stands(p, self.owner):
                    return p["id"] or p["name"].lower()
        return None

    def check(self, box: Box):
        if self.finder and box.service:
            self.finder.look_up(box.service, again=True)


class Finder(threading.Thread):
    """Listens for dew boxes all the time and tells DewBoxes. Sends only Bonjour questions and
    GET /api/status to boxes that announced themselves."""

    def __init__(self, boxes: DewBoxes, stop: threading.Event, zeroconf_mod=None, addresses=None, read=get_found):
        super().__init__(name="dew-finder", daemon=True)
        self.boxes, self.stop, self.mod, self.read = boxes, stop, zeroconf_mod, read
        if addresses is None:
            from .bonjour import local_ipv4 as addresses
        self.addresses = addresses
        self.todo: queue.Queue = queue.Queue()
        self.looked: Dict[str, float] = {}
        self.zc = self.browser = None
        boxes.finder = self

    # Bonjour's callbacks (its own thread): only note the name, the reading happens in run().
    def add_service(self, zc, type_, name):
        self.todo.put((name, 0))

    update_service = add_service

    def remove_service(self, zc, type_, name):
        self.boxes.gone(name)
        self.todo.put((name, None))                 # and stop trying it

    def look_up(self, service: str, again: bool = False):
        now = time.monotonic()
        if again and now - self.looked.get(service, -1e9) < CHECK_AGAIN_S:
            return
        self.looked[service] = now
        self.todo.put((service, 0))

    def _start(self):
        self.zc = self.mod.Zeroconf(ip_version=self.mod.IPVersion.V4Only)
        self.browser = self.mod.ServiceBrowser(self.zc, KIND, self)

    def _close(self):
        zc, self.zc = self.zc, None
        browser, self.browser = self.browser, None
        for end in (browser and browser.cancel, zc and zc.close):   # close() alone leaves the browser's thread
            if end:
                try:
                    end()
                except Exception as e:
                    log.debug("stopping the listening: %s", e)

    def _read(self, service: str) -> bool:
        """Learn who this is. False: a dew box that didn't answer (yet)."""
        info = self.zc.get_service_info(KIND, service, timeout=2000)
        if not info:
            return False
        if b"adc" not in (info.properties or {}):
            return True                             # some other web page (printers, NAS...): left alone
        ips = [a for a in info.parsed_addresses() if ":" not in a and ipaddress.ip_address(a).is_private]
        for ip in ips:
            url = f"http://{ip}{'' if info.port in (80, None) else f':{info.port}'}/api/status"
            try:
                st = self.read(url)
                twin = self.boxes.twin_of(st, url, service)
                if twin and not self._answers(twin):
                    twin = None                     # the same box, moved
                self.boxes.seen(st, url, service, info.server or "", twin)
                return True
            except (OSError, ValueError) as e:
                log.debug("dew box %s at %s: %s", service, ip, e)
        return False

    def _answers(self, box: Box) -> bool:
        try:
            return box.same(self.read(box.url))
        except (OSError, ValueError):
            return False

    def run(self):
        if self.mod is None:
            try:
                import zeroconf
                self.mod = zeroconf
            except ImportError:
                log.info("not looking for dew boxes on the network (no zeroconf package); dew_url still works")
                return
        ips, at = None, None
        later: Dict[str, tuple] = {}                # service -> (when to try it again, tries so far)
        while not self.stop.is_set():
            now = time.monotonic()
            if at is None or now - at >= NETWORK_CHECK_S:
                at, new = now, self.addresses()
                if new and (self.zc is None or new != ips):
                    if self.zc:
                        self._close()
                        self.boxes.all_gone()
                    later.clear()
                    try:
                        self._start()
                        if ips is None:
                            log.info("listening for dew boxes on the network")
                        ips = new
                    except Exception as e:          # no network yet, port refused...: try again soon
                        log.debug("listening for dew boxes: %s", e)
                        self._close()
            for service in [s for s, (when, _) in later.items() if when <= now]:
                self.todo.put((service, later.pop(service)[1]))
            try:
                service, tries = self.todo.get(timeout=1.0)
            except queue.Empty:
                continue
            later.pop(service, None)
            if self.zc is None or tries is None:
                continue
            try:
                ok = self._read(service)
            except Exception as e:
                log.debug("dew box %s: %s", service, e)
                ok = False
            if not ok:
                tries = min(tries + 1, READ_TRIES)
                wait = SLOW_AGAIN_S if tries == READ_TRIES else 3 * 2 ** (tries - 1)
                later[service] = (time.monotonic() + wait, tries)
        self._close()
