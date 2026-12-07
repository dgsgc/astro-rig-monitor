"""Apple Push Notification service (APNs) client for the iPhone Live Activity (arm/live.py).

Pushes are signed with a token made from your own APNs key (.p8, from your Apple developer
account: Certificates, IDs & Profiles > Keys). Python's standard library has no HTTP/2, which
APNs requires, so the request goes through the `curl` command (macOS and most Linux builds have
HTTP/2), and the ES256 signature through the `openssl` command. No extra Python packages.

Keep the .p8 file out of any repository: anyone with it can push to your app.

The App Store app can't work that way (its key is the publisher's), so `RelayApns` sends the
same pushes to the project's push relay (`relay/` in this repository, a Cloudflare Worker),
which signs them and passes them on. It has the same `send()`, so arm/live.py doesn't care.
"""

import base64
import json
import logging
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from typing import Optional, Tuple

from . import __version__

log = logging.getLogger(__name__)

HOSTS = {"development": "https://api.sandbox.push.apple.com",
         "production": "https://api.push.apple.com"}
TOKEN_LIFE_S = 40 * 60       # Apple wants a new token between 20 and 60 minutes
TIMEOUT_S = 20


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def der_to_raw(der: bytes, size: int = 32) -> bytes:
    """openssl gives an ECDSA signature as DER (SEQUENCE of two INTEGERs); JWT wants r || s."""
    if len(der) < 8 or der[0] != 0x30:
        raise ValueError("not a DER signature")
    i = 2 if der[1] < 0x80 else 2 + (der[1] & 0x7F)
    out = b""
    for _ in range(2):
        if der[i] != 0x02:
            raise ValueError("not a DER integer")
        n = der[i + 1]
        v = der[i + 2:i + 2 + n].lstrip(b"\0")
        if len(v) > size:
            raise ValueError("integer too long")
        out += v.rjust(size, b"\0")
        i += 2 + n
    return out


class Apns:
    def __init__(self, key_file: str, key_id: str, team_id: str, bundle_id: str,
                 curl: str = "curl", openssl: str = "openssl", hosts: Optional[dict] = None):
        self.key_file = os.path.expanduser(key_file)
        self.key_id, self.team_id, self.bundle_id = key_id, team_id, bundle_id
        self.curl, self.openssl = curl, openssl
        self.hosts = hosts or HOSTS
        self._token: Optional[Tuple[str, float]] = None
        self._lock = threading.Lock()

    def check(self):
        """Raises if the key can't be read or used, so a bad setting shows at start-up."""
        if not os.path.exists(self.key_file):
            raise ValueError(f"[ios] key_file not found: {self.key_file}")
        self.token(force=True)

    def token(self, force: bool = False) -> str:
        with self._lock:
            now = time.time()
            if not force and self._token and now - self._token[1] < TOKEN_LIFE_S:
                return self._token[0]
            head = _b64(json.dumps({"alg": "ES256", "kid": self.key_id}, separators=(",", ":")).encode())
            body = _b64(json.dumps({"iss": self.team_id, "iat": int(now)}, separators=(",", ":")).encode())
            signing = f"{head}.{body}".encode()
            p = subprocess.run([self.openssl, "dgst", "-sha256", "-sign", self.key_file], input=signing,
                               capture_output=True, timeout=TIMEOUT_S)
            if p.returncode != 0:
                raise RuntimeError("openssl couldn't sign with the APNs key: "
                                   + p.stderr.decode(errors="replace").strip()[:200])
            tok = f"{head}.{body}.{_b64(der_to_raw(p.stdout))}"
            self._token = (tok, now)
            return tok

    def send(self, device_token: str, payload: dict, env: str = "production", priority: int = 5,
             push_type: str = "liveactivity") -> Tuple[int, str]:
        """Sends one push. Returns (HTTP status, Apple's reason or ""). 200 = accepted;
        410 or 400 BadDeviceToken = the token is dead and should be forgotten."""
        if not all(c in "0123456789abcdefABCDEF" for c in device_token):
            return 400, "BadDeviceToken"
        topic = self.bundle_id + (".push-type.liveactivity" if push_type == "liveactivity" else "")
        url = f"{self.hosts.get(env, self.hosts['production'])}/3/device/{device_token}"
        # Headers go in through a config on stdin, so the token never shows in the process list.
        cfg = "\n".join([
            f'header = "authorization: bearer {self.token()}"',
            f'header = "apns-topic: {topic}"',
            f'header = "apns-push-type: {push_type}"',
            f'header = "apns-priority: {priority}"',
            f'header = "apns-expiration: {int(time.time()) + 3600}"',
            'header = "content-type: application/json"',
        ])
        body = json.dumps(payload, separators=(",", ":"))
        args = [self.curl, "--http2", "-sS", "--max-time", str(TIMEOUT_S), "-K", "-", "-o", "-",
                "-w", "\n%{http_code}", "--data-binary", body, url]
        try:
            p = subprocess.run(args, input=cfg.encode(), capture_output=True, timeout=TIMEOUT_S + 5)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 0, str(e)
        out = p.stdout.decode(errors="replace")
        text, _, code = out.rpartition("\n")
        try:
            status = int(code)
        except ValueError:
            return 0, (p.stderr.decode(errors="replace").strip() or out)[:200]
        reason = ""
        if text.strip():
            try:
                reason = json.loads(text).get("reason", "")
            except ValueError:
                reason = text.strip()[:200]
        if status == 403 and reason in ("ExpiredProviderToken", "InvalidProviderToken"):
            with self._lock:
                self._token = None
        return status, reason


DEFAULT_RELAY = "https://astro-rig-monitor-push.dgsgc.workers.dev"


class RelayApns:
    """Sends pushes through the push relay instead of straight to Apple (for the App Store app)."""

    def __init__(self, url: str = "", timeout: float = TIMEOUT_S):
        self.url = (url or DEFAULT_RELAY).rstrip("/")
        self.timeout = timeout
        self._tls = None

    def _call(self, path: str, body: Optional[dict] = None) -> Tuple[int, dict]:
        data = json.dumps(body, separators=(",", ":")).encode() if body is not None else None
        req = urllib.request.Request(self.url + path, data=data, method="POST" if data else "GET",
                                     headers={"content-type": "application/json",
                                              "user-agent": f"astro-rig-monitor/{__version__}"})
        if self._tls is None:
            from .sky import _tls_context      # certifi where there is one (python.org's Python has no roots)
            self._tls = _tls_context()
        try:
            with urllib.request.urlopen(req, timeout=self.timeout, context=self._tls) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}
        except (OSError, ValueError) as e:
            return 0, {"error": str(e)}

    def check(self):
        status, body = self._call("/")
        if status != 200 or not body.get("ok"):
            raise ValueError(f"push relay {self.url} didn't answer ({status} {body.get('error', '')})".strip())

    def send(self, device_token: str, payload: dict, env: str = "production", priority: int = 5,
             push_type: str = "liveactivity") -> Tuple[int, str]:
        """Same answers as Apns.send: Apple's status and reason, passed back by the relay.
        If the relay itself refuses (bad request, too many), the status is the relay's."""
        status, body = self._call("/v1/push", {"token": device_token, "env": env, "priority": priority,
                                               "push_type": push_type, "payload": payload})
        if status == 200 and "status" in body:
            return int(body["status"]), body.get("reason", "")
        return status, "relay: " + str(body.get("error", "no answer"))[:200]
