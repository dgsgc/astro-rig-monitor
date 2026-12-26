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

MANAGE_HOSTS = {"development": "https://api-manage-broadcast.sandbox.push.apple.com:2195",
                "production": "https://api-manage-broadcast.push.apple.com:2196"}
HOSTS = {"development": "https://api.sandbox.push.apple.com",
         "production": "https://api.push.apple.com"}
KEEP_S = {"start": 4 * 3600, "end": 4 * 3600}    # Apple keeps these this long for a phone that's off; others 1 h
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
                 curl: str = "curl", openssl: str = "openssl", hosts: Optional[dict] = None,
                 manage_hosts: Optional[dict] = None):
        self.key_file = os.path.expanduser(key_file)
        self.key_id, self.team_id, self.bundle_id = key_id, team_id, bundle_id
        self.curl, self.openssl = curl, openssl
        self.hosts = hosts or HOSTS
        self.manage_hosts = manage_hosts or MANAGE_HOSTS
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
        return self._push(f"/3/device/{device_token}", {"apns-topic": topic}, payload, env, priority, push_type)

    def send_channel(self, channel: str, payload: dict, env: str = "production", priority: int = 5) -> Tuple[int, str]:
        """Sends a Live Activity update or end to everyone on a channel (here: one phone's activity)."""
        return self._push(f"/4/broadcasts/apps/{self.bundle_id}", {"apns-channel-id": channel}, payload, env, priority,
                          "liveactivity")

    def new_channel(self, env: str = "production") -> Tuple[Optional[str], str]:
        """Makes a channel: (its id, "") or (None, why not)."""
        status, reason, head = self._request(self._channels(env), "POST", {"content-type": "application/json"},
                                             {"message-storage-policy": 1, "push-type": "LiveActivity"})
        channel = head.get("apns-channel-id")
        return (channel, "") if status == 201 and channel else (None, f"{status} {reason}".strip())

    def delete_channel(self, channel: str, env: str = "production") -> Tuple[int, str]:
        return self._request(self._channels(env), "DELETE", {"apns-channel-id": channel})[:2]

    def _channels(self, env: str) -> str:
        return f"{self.manage_hosts.get(env, self.manage_hosts['production'])}/1/apps/{self.bundle_id}/channels"

    def _push(self, path: str, headers: dict, payload: dict, env: str, priority: int, push_type: str):
        keep = KEEP_S.get(payload.get("aps", {}).get("event"), 3600)
        return self._request(self.hosts.get(env, self.hosts["production"]) + path, "POST", {
            **headers, "apns-push-type": push_type, "apns-priority": priority,
            "apns-expiration": int(time.time()) + keep, "content-type": "application/json"}, payload)[:2]

    def _request(self, url: str, method: str, headers: dict, body: Optional[dict] = None) -> Tuple[int, str, dict]:
        """(HTTP status, Apple's reason or "", response headers)."""
        # Headers go in through a config on stdin, so the token never shows in the process list.
        cfg = "\n".join([f'header = "authorization: bearer {self.token()}"']
                        + [f'header = "{k}: {v}"' for k, v in headers.items()])
        args = [self.curl, "--http2", "-sS", "-i", "--max-time", str(TIMEOUT_S), "-K", "-", "-o", "-",
                "-w", "\n%{http_code}", "-X", method]
        if body is not None:
            args += ["--data-binary", json.dumps(body, separators=(",", ":"))]
        try:
            p = subprocess.run(args + [url], input=cfg.encode(), capture_output=True, timeout=TIMEOUT_S + 5)
        except (OSError, subprocess.TimeoutExpired) as e:
            return 0, str(e), {}
        out, _, code = p.stdout.decode(errors="replace").rpartition("\n")
        try:
            status = int(code)
        except ValueError:
            status = 0
        if not status:
            return 0, (p.stderr.decode(errors="replace").strip() or out)[:200], {}
        top, _, text = out.replace("\r\n", "\n").partition("\n\n")
        while text.startswith("HTTP/"):         # an interim answer (100, or a proxy's) came first
            top, _, text = text.partition("\n\n")
        head = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in top.split("\n")[1:])}
        reason = ""
        if text.strip():
            try:
                reason = json.loads(text).get("reason", "")
            except ValueError:
                reason = text.strip()[:200]
        if status == 403 and reason in ("ExpiredProviderToken", "InvalidProviderToken"):
            with self._lock:
                self._token = None
        return status, reason, head


DEFAULT_RELAY = "https://astro-rig-monitor-push.dgsgc.workers.dev"


class RelayApns:
    """Sends pushes through the push relay instead of straight to Apple (for the App Store app)."""

    def __init__(self, url: str = "", timeout: float = TIMEOUT_S):
        self.url = (url or DEFAULT_RELAY).rstrip("/")
        self.timeout = timeout
        self.gap = 0.0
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
        return self._push({"token": device_token, "env": env, "priority": priority,
                           "push_type": push_type, "payload": payload})

    def send_channel(self, channel: str, payload: dict, env: str = "production", priority: int = 5) -> Tuple[int, str]:
        return self._push({"channel": channel, "env": env, "priority": priority,
                           "push_type": "liveactivity", "payload": payload})

    def new_channel(self, env: str = "production") -> Tuple[Optional[str], str]:
        status, reason, body = self._answer("/v1/channel", {"env": env})
        channel = body.get("channel")
        return (channel, "") if status == 201 and channel else (None, f"{status} {reason}".strip())

    def delete_channel(self, channel: str, env: str = "production") -> Tuple[int, str]:
        return self._answer("/v1/channel", {"env": env, "delete": channel})[:2]

    def _push(self, body: dict) -> Tuple[int, str]:
        status, reason, answer = self._answer("/v1/push", body)
        gap = answer.get("gap")
        if isinstance(gap, (int, float)) and gap > 0:
            self.gap = min(gap, 900)            # how often the relay wants routine updates, at most
        return status, reason

    def _answer(self, path: str, body: dict) -> Tuple[int, str, dict]:
        status, answer = self._call(path, body)
        if not isinstance(answer, dict):
            answer = {}
        if status == 200 and "status" in answer:
            return int(answer["status"]), str(answer.get("reason") or ""), answer
        return status, "relay: " + str(answer.get("error", "no answer"))[:200], answer
