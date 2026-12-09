"""The last sub's picture for an ASIAIR rig, from the small JPEG it saves beside each frame.

An ASIAIR saves every light frame as a FITS file on its network share (SMB, guest access), and
next to it a small JPEG thumbnail with the same name ending `_thn.jpg`:
  Autorun/Light/M 31/Light_M 31_120.0s_Bin1_2600MC_gain100_20261112-201000_-10.0C_0001.fit
  Autorun/Light/M 31/Light_M 31_120.0s_Bin1_2600MC_gain100_20261112-201000_-10.0C_0001_thn.jpg
(Plan/Light/... for plans.) With `share` set on an ASIAIR rig, the monitor looks for the newest
thumbnail every `share_poll_s` while the rig is on, and shows it like N.I.N.A.'s last-sub preview
(/sub/<rig>.jpg on the web page, the iPhone app's rig screen).

Read-only: it only lists folders and opens thumbnails for reading, as a guest, with the
smbprotocol package (pip install smbprotocol). Nothing is mounted, written or deleted. The FITS
files are never read. A share that can't be read just means no picture; it's never a fault.

ShareFolder/NewestThumb are plain file-system logic (tests use a local folder); SmbFolder is the
real share; ShareReader is the polling thread.
"""

import logging
import os
import threading
import time
from typing import Iterator, List, Optional, Tuple

log = logging.getLogger("arm.share")

THUMB = "_thn.jpg"
MAX_BYTES = 3_000_000
FIND_AGAIN_S = 600          # look for the Light folders again this often when none was found
Entry = Tuple[str, bool, float]     # name, is a folder, modification time


class LocalFolder:
    """A folder on this computer laid out like the share (tests, or a share mounted by hand)."""

    def __init__(self, root: str):
        self.root = root

    def scan(self, rel: str) -> Iterator[Entry]:
        with os.scandir(os.path.join(self.root, *[p for p in rel.split("/") if p])) as it:
            for e in it:
                yield e.name, e.is_dir(), e.stat().st_mtime

    def read(self, rel: str, limit: int) -> bytes:
        with open(os.path.join(self.root, *rel.split("/")), "rb") as f:
            return f.read(limit)

    def close(self):
        pass


_NTLM_PATCHED = False


def _smbclient():
    """smbclient, set up for this system. On Windows, pyspnego hands NTLM to Windows' own SSPI,
    which refuses a guest login with no password, so use pyspnego's built-in NTLM there too (as
    Mac and Linux do anyway). The same fix as Astro Session Downloader's."""
    global _NTLM_PATCHED
    import smbclient
    if os.name == "nt" and not _NTLM_PATCHED:
        import spnego
        original = spnego.client

        def client(*args, **kwargs):
            if kwargs.get("protocol") == "ntlm":
                kwargs["options"] = (kwargs.get("options") or spnego.NegotiateOptions.none) \
                    | spnego.NegotiateOptions.use_ntlm
            return original(*args, **kwargs)

        spnego.client = client
        _NTLM_PATCHED = True
    return smbclient


class SmbFolder:
    """The ASIAIR's share, as a guest (as Astro Session Downloader does). Read-only by design."""

    def __init__(self, host: str, share: str, timeout: float = 15):
        smbclient = _smbclient()        # smbprotocol; ImportError when it isn't installed
        self._smb = smbclient
        self.host = host
        self.root = f"\\\\{host}\\{share}"
        try:
            # Guest sessions can't sign, so SMB 3's secure-negotiate check must be off for them.
            smbclient.ClientConfig(require_secure_negotiate=False)
        except TypeError:
            pass
        try:
            smbclient.register_session(host, username="guest", password="", connection_timeout=timeout,
                                       auth_protocol="ntlm", require_signing=False)
        except TypeError:       # older smbprotocol
            smbclient.register_session(host, username="guest", password="", connection_timeout=timeout,
                                       auth_protocol="ntlm")

    def _path(self, rel: str) -> str:
        return self.root + "".join("\\" + p for p in rel.split("/") if p)

    def scan(self, rel: str) -> Iterator[Entry]:
        for e in self._smb.scandir(self._path(rel)):
            yield e.name, e.is_dir(), e.stat().st_mtime

    def read(self, rel: str, limit: int) -> bytes:
        with self._smb.open_file(self._path(rel), mode="rb") as f:
            return f.read(limit)

    def close(self):
        try:
            self._smb.delete_session(self.host)
        except Exception:
            pass


def _scan(folder, rel: str) -> List[Entry]:
    try:
        return [e for e in folder.scan(rel) if not e[0].startswith(".")]
    except OSError:
        return []


def light_folders(folder) -> List[str]:
    """The share's Light folders: Autorun/Light, Plan/Light, or one level deeper (Image/Plan/Light)."""
    found = []
    for name, is_dir, _ in _scan(folder, ""):
        if not is_dir:
            continue
        for sub, sub_dir, _ in _scan(folder, name):
            if not sub_dir:
                continue
            if sub.lower() == "light":
                found.append(f"{name}/{sub}")
            else:
                found += [f"{name}/{sub}/{x}" for x, d, _ in _scan(folder, f"{name}/{sub}") if d and x.lower() == "light"]
    return found


def newest_thumb(folder, lights: List[str], target: Optional[str] = None) -> Optional[Tuple[str, float]]:
    """(path, time) of the newest `_thn.jpg` in the Light folders: in the folder named after the
    current target if there is one, else in the most recently changed target folder."""
    best = None
    for light in lights:
        entries = _scan(folder, light)
        dirs = [(n, t) for n, d, t in entries if d]
        places = [light]                    # thumbnails straight in Light/ too
        named = [n for n, _ in dirs if target and n.strip().lower() == target.strip().lower()]
        if named:
            places.append(f"{light}/{named[0]}")
        elif dirs:
            places.append(f"{light}/{max(dirs, key=lambda x: x[1])[0]}")
        for place in places:
            for n, d, t in (entries if place == light else _scan(folder, place)):
                if not d and n.lower().endswith(THUMB) and (best is None or t > best[1]):
                    best = (f"{place}/{n}", t)
    return best


class ShareReader(threading.Thread):
    """Looks for the newest thumbnail while the rig is on. Read-only."""

    def __init__(self, monitor, stop: threading.Event, on_sub, open_folder=None):
        super().__init__(name=f"share-{monitor.s.id}", daemon=True)
        self.m = monitor
        self.stop = stop
        self.on_sub = on_sub
        self.open_folder = open_folder or (lambda: SmbFolder(monitor.s.host, monitor.s.share))
        self.folder = None
        self.lights: List[str] = []
        self.lights_at = 0.0
        self.sent: Optional[Tuple[str, float]] = None
        self._said = None

    def poll(self, now: float):
        if self.folder is None:
            self.folder = self.open_folder()
            self.lights, self.lights_at = [], 0.0
        if not self.lights and now - self.lights_at > (FIND_AGAIN_S if self.lights_at else 0):
            self.lights, self.lights_at = light_folders(self.folder), now
            log.info("[%s] share %s: %s", self.m.s.id, self.m.s.share,
                     ", ".join(self.lights) if self.lights else "no Light folder yet")
        plan = self.m.plan or {}
        got = newest_thumb(self.folder, self.lights, plan.get("target")) if self.lights else None
        if got and got != self.sent:
            data = self.folder.read(got[0], MAX_BYTES + 1)
            self.sent = got
            if data.startswith(b"\xff\xd8") and len(data) <= MAX_BYTES:
                self.on_sub(self.m.s.id, data, got[1])

    def run(self):
        while not self.stop.is_set():
            if getattr(self.m, "asleep", False) and self.folder is not None:
                self.folder.close()         # daytime sleep: no SMB session held either
                self.folder = None
            if self.m.link == "up":         # only while the rig is on: an ASIAIR that's off isn't asked
                try:
                    self.poll(time.time())
                    ok = True
                except ImportError:
                    log.warning("[%s] share is set but the smbprotocol package isn't installed "
                                "(pip install smbprotocol): no sub pictures", self.m.s.id)
                    return
                except Exception as e:      # smbprotocol raises many kinds: all mean "couldn't read it"
                    ok = False
                    log.debug("[%s] share: %s", self.m.s.id, e)
                    if self.folder is not None:
                        self.folder.close()
                    self.folder = None
                if ok != self._said:
                    log.info("[%s] share %s %s", self.m.s.id, self.m.s.share, "readable" if ok else "not readable")
                    self._said = ok
            self.stop.wait(self.m.s.share_poll_s)
