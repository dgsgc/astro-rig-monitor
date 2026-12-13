"""Entry points for the Microsoft Store package, which need no command-line arguments.

Windows starts a package's startup tasks without the arguments the Start menu passes (uap10:Parameters),
so `pythonw.exe -m armwin.tray` would start as a bare `pythonw.exe`, find nothing to run and quit. The
package therefore has copies of pythonw.exe named after what they start, and the bundled Python's
astro-rig-monitor.pth imports this module at start-up: under one of those names it starts the real
program with the usual flags and quits. Under any other name (pythonw.exe, python.exe) it does nothing.
"""

import os
import subprocess
import sys
from pathlib import Path

ENTRIES = {"astrorigmonitor": "armwin.tray", "astrorigmonitorbackground": "armwin.launcher"}


def run():
    exe = Path(sys.executable)
    module = ENTRIES.get(exe.stem.lower())
    if not module:
        return
    subprocess.Popen([str(exe.with_name("pythonw.exe")), "-s", "-B", "-m", module], cwd=str(exe.parents[1]),
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                     creationflags=0x08000000)       # CREATE_NO_WINDOW
    os._exit(0)


run()
