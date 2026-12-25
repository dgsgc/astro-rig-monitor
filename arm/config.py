"""Load the bridge's TOML settings file (see config.example.toml)."""

import dataclasses
import tomllib
from dataclasses import dataclass, field
from typing import List, Optional

from .monitor import RigSettings

ARCSEC_PER_RADIAN_OVER_1000 = 206.265   # arcsec/px = 206.265 * pixel_um / focal_mm


@dataclass
class MqttSettings:
    enabled: bool = False       # only needed for an MQTT display (docs/mqtt-spec.md) or Home Assistant
    prefix: str = "arm"         # every topic starts with this
    host: str = "127.0.0.1"
    port: int = 1883
    username: Optional[str] = None
    password: Optional[str] = None
    tls: bool = False
    ca_file: Optional[str] = None
    keepalive: int = 60


@dataclass
class WebSettings:
    enabled: bool = False
    host: str = "0.0.0.0"       # all interfaces: LAN and Tailscale. "127.0.0.1" = this computer only
    port: int = 8080
    allow_origin: str = ""      # e.g. "*": lets a page served from elsewhere read /events and /state.json
    setup_from_lan: bool = False  # True: the setup page (/setup) also works from other computers
    announce: bool = True       # announce the page on the home network (Bonjour), so the iPhone app finds it


@dataclass
class ReportSettings:
    enabled: bool = False
    at: str = "08:00"                  # local time to build last night's report
    nights_dir: str = "nights"         # the night recorder's files (relative to where the bridge runs)
    reports_dir: str = "reports"
    keep_days: int = 30                # recordings and reports older than this are deleted
    archive_dir: str = ""              # if set: each finished night is also copied here, gzipped, and kept


@dataclass
class NotifySettings:
    """Phone / chat alerts (arm/notify.py). Set ntfy_url, discord_webhook, or both."""
    enabled: bool = False
    level: str = "alert"                  # lowest level that notifies: "alert" or "warn"
    clear: bool = True                    # also say when a rig is back to normal or finished
    repeat_min: float = 0                 # remind every N minutes while a rig stays in alert; 0 = never
    ntfy_url: Optional[str] = None        # e.g. "https://ntfy.sh/a-long-random-topic-name"
    ntfy_token: Optional[str] = None      # only for a protected ntfy topic or your own ntfy server
    discord_webhook: Optional[str] = None # a channel's webhook URL

    def __post_init__(self):
        if self.level not in ("alert", "warn"):
            raise ValueError("notify level must be 'alert' or 'warn'")
        if self.enabled and not (self.ntfy_url or self.discord_webhook):
            raise ValueError("[notify] needs ntfy_url or discord_webhook")


@dataclass
class IosSettings:
    """iPhone Live Activity (arm/live.py). For the App Store app, pushes go through the project's push
    relay (nothing to set). For an app you built yourself, give your own APNs key instead."""
    enabled: bool = False
    relay: str = ""                       # push relay address; empty = the project's own (DEFAULT_RELAY)
    key_file: str = ""                    # your own APNs key (.p8), only for an app you built yourself
    key_id: str = ""                      # its 10-character Key ID
    team_id: str = ""                     # your developer Team ID
    bundle_id: str = ""                   # the iPhone app's bundle ID, as you built it
    rows: int = 4                         # rigs on the Lock Screen (it fits about 4)
    sound: str = "alert"                  # "alert": a sound only on ALERT; "warn": on WARN as well
    restart_h: float = 7.5                # iOS ends an activity after 8 hours; start a fresh one before
    devices_file: str = "ios-devices.json"   # where the phones' tokens are kept

    def __post_init__(self):
        if self.sound not in ("alert", "warn"):
            raise ValueError("[ios] sound must be 'alert' or 'warn'")
        if self.enabled and self.key_file:
            missing = [k for k in ("key_id", "team_id", "bundle_id") if not getattr(self, k)]
            if missing:
                raise ValueError("[ios] key_file also needs " + ", ".join(missing))
        self.rows = max(1, min(int(self.rows), 6))


@dataclass
class BridgeConfig:
    bridge_id: str = "main"
    log_file: Optional[str] = None
    mqtt: MqttSettings = field(default_factory=MqttSettings)
    web: WebSettings = field(default_factory=WebSettings)
    report: ReportSettings = field(default_factory=ReportSettings)
    notify: NotifySettings = field(default_factory=NotifySettings)
    ios: IosSettings = field(default_factory=IosSettings)
    rigs: List[RigSettings] = field(default_factory=list)


def guide_scale(pixel_um: float, focal_mm: float, binning: int = 1) -> float:
    return ARCSEC_PER_RADIAN_OVER_1000 * pixel_um * binning / focal_mm


def _rig(rig_id: str, raw: dict, defaults: dict) -> RigSettings:
    merged = {**defaults, **raw}
    if "guide_scale" not in merged and {"guide_pixel_um", "guide_focal_mm"} <= merged.keys():
        merged["guide_scale"] = guide_scale(merged["guide_pixel_um"], merged["guide_focal_mm"],
                                            merged.get("guide_binning", 1))
    for k in ("guide_pixel_um", "guide_focal_mm", "guide_binning", "enabled"):
        merged.pop(k, None)
    if "warn" in merged and "alert" not in merged:        # one level given: the other keeps the usual 1.5x
        merged["alert"] = round(merged["warn"] * 1.5, 2)
    elif "alert" in merged and "warn" not in merged:
        merged["warn"] = round(merged["alert"] / 1.5, 2)
    known = {f.name for f in dataclasses.fields(RigSettings)}
    unknown = set(merged) - known
    if unknown:
        raise ValueError(f"rig {rig_id}: unknown setting(s) {', '.join(sorted(unknown))}")
    return RigSettings(id=rig_id, **merged)


def load(path: str) -> BridgeConfig:
    with open(path, "rb") as f:
        raw = tomllib.load(f)
    cfg = BridgeConfig(
        bridge_id=raw.get("bridge_id", "main"),
        log_file=raw.get("log_file"),
        mqtt=MqttSettings(**{"enabled": "mqtt" in raw, **raw.get("mqtt", {})}),
        web=WebSettings(**{"enabled": "web" in raw, **raw.get("web", {})}),
        report=ReportSettings(**{"enabled": "report" in raw, **raw.get("report", {})}),
        notify=NotifySettings(**{"enabled": "notify" in raw, **raw.get("notify", {})}),
        ios=IosSettings(**{"enabled": "ios" in raw, **raw.get("ios", {})}),
    )
    defaults = raw.get("defaults", {})
    for rig_id, rig_raw in raw.get("rigs", {}).items():
        if not rig_raw.get("enabled", True):
            continue
        if not rig_id.replace("_", "").isalnum() or rig_id.lower() != rig_id:
            raise ValueError(f"rig id {rig_id!r}: use lowercase letters, digits and _")
        cfg.rigs.append(_rig(rig_id, rig_raw, defaults))
    if not cfg.rigs:
        raise ValueError("no enabled rigs in config")
    used = {cfg.web.port: "[web] port"} if cfg.web.enabled else {}
    for r in cfg.rigs:
        for k in ("relay_port", "relay_app_port"):
            p = getattr(r, k)
            if p is None:
                continue
            if p in used:
                raise ValueError(f"rig {r.id}: {k} {p} is already used by {used[p]}")
            used[p] = f"rig {r.id} {k}"
    return cfg
