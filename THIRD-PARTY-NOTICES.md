# Third-party software

Astro Rig Monitor itself is under the MIT licence ([LICENSE](LICENSE)). The Mac and Windows apps, the Docker
image and the Raspberry Pi install also include the following open-source software, unchanged. Each keeps its
own licence; the full texts come with each package (its `*.dist-info` folder) and at the links below.

| Software | Used for | Licence |
|---|---|---|
| [Python](https://www.python.org/) (Mac and Windows apps: [python-build-standalone](https://github.com/astral-sh/python-build-standalone)) | runs the monitor | PSF-2.0, with its own bundled libraries (OpenSSL: Apache-2.0, and others listed in the build) |
| [paho-mqtt](https://github.com/eclipse-paho/paho.mqtt.python) | MQTT to displays | EPL-2.0 or BSD-3-Clause (EDL-1.0) |
| [Pillow](https://github.com/python-pillow/Pillow) | all-sky pictures | MIT-CMU |
| [certifi](https://github.com/certifi/python-certifi) | HTTPS root certificates | MPL-2.0 |
| [smbprotocol](https://github.com/jborean93/smbprotocol), [pyspnego](https://github.com/jborean93/pyspnego) | ASIAIR share thumbnails | MIT |
| [cryptography](https://github.com/pyca/cryptography), [cffi](https://github.com/python-cffi/cffi), [pycparser](https://github.com/eliben/pycparser) | needed by smbprotocol | Apache-2.0 or BSD-3-Clause; MIT-0; BSD-3-Clause |
| [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf) | announcing the web page on the network where the computer has no Bonjour tool | **LGPL-2.1-or-later** |
| [ifaddr](https://github.com/ifaddr/ifaddr) | needed by zeroconf | MIT |
| [pystray](https://github.com/moses-palmer/pystray) (Windows app only) | the tray icon | **LGPL-3.0** |
| [qrcode](https://github.com/lincolnloop/python-qrcode) (Windows app only) | the phone QR code | BSD-3-Clause |
| [six](https://github.com/benjaminp/six) (Windows app only) | needed by pystray | MIT |

**Docker image:** built on the official [`python:3.12-slim`](https://hub.docker.com/_/python) image, which is
Debian with Python. Its Debian packages keep their own licences (mostly GPL, LGPL, BSD and MIT); the list and texts
are inside the image under `/usr/share/doc/*/copyright`.

**ESP32 desk display firmware** (built by you from `esp32/`; no binaries are published) uses these libraries:

| Software | Used for | Licence |
|---|---|---|
| [Arduino core for the ESP32](https://github.com/espressif/arduino-esp32) (with Espressif's ESP-IDF) | the board itself, Wi-Fi, updates | LGPL-2.1-or-later; ESP-IDF Apache-2.0 |
| [LVGL](https://github.com/lvgl/lvgl) 8.4 | the screen | MIT |
| [PubSubClient](https://github.com/knolleary/pubsubclient) | MQTT | MIT |
| [ArduinoJson](https://github.com/bblanchon/ArduinoJson) 7 | reading the monitor's messages | MIT |
| [JPEGDEC](https://github.com/bitbank2/JPEGDEC) | sky pictures | Apache-2.0 |

The iPhone, iPad and Apple TV app and the push relay (`relay/`) use no third-party code.

**LGPL packages (zeroconf, pystray):** they are included as ordinary, unmodified Python packages that the
monitor imports. You may replace them with your own version, built from their source at the links above: in
the apps they are plain files in the bundled Python's `site-packages` folder (Mac: inside
`Astro Rig Monitor.app/Contents/Resources/python`; Windows: the program's `python` folder); elsewhere, `pip
install` your version into the monitor's environment. The source of the versions we ship is available from
their projects' release pages, or from us on request through this repository's issues.
