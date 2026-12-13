"""Optional, time-limited ConvoStreamer launcher. Never imported by the bridge."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import time


BYPASS = {
    "ConvoProxy_PassThru": "y",
    "ConvoProxy_PassThru_In_Spe": "y",
    "ConvoProxy_Convolving": "n",
}


def remaining(start, now):
    left = start + 86400 - now
    if not 0 < left <= 86400:
        raise ValueError("Outside the configured trial window")
    return left


def regular(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("Expected a regular file without symlinks")
    return path


def settings(raw):
    return {k.strip(): v.strip() for k, v in (
        line.split("=", 1) for line in raw.decode().splitlines() if "=" in line
    )}


def bypass(path, expected):
    """Preserve interrupted settings before reverting to pass-through."""
    regular(path)
    if path.stat().st_size > 2**20:
        raise ValueError("Oversized settings")
    raw = path.read_bytes()
    prefs = settings(raw)
    for key, value in expected.items():
        if not value or prefs.get(key) != value:
            raise ValueError("Unexpected setting: " + key)
    if all(prefs.get(k) == v for k, v in BYPASS.items()):
        return

    rollback = path.parents[2] / "rollback24"
    if rollback.resolve(strict=True) != rollback or not rollback.is_dir():
        raise ValueError("Invalid rollback directory")
    saved = rollback / ("interrupted-" + hashlib.sha256(raw).hexdigest() + ".txt")
    if not saved.exists():
        with saved.open("xb") as out:
            out.write(raw)
            out.flush()
            os.fsync(out.fileno())
    if regular(saved).read_bytes() != raw:
        raise ValueError("Rollback copy differs")

    # Replace every occurrence so first- and last-value parsers agree.
    lines = [line for line in raw.decode().splitlines()
             if line.partition("=")[0].strip() not in BYPASS]
    lines.extend(f"{key} = {value}" for key, value in BYPASS.items())
    updated = ("\r\n".join(lines) + "\r\n").encode()
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as out:
        tmp = Path(out.name)
        out.write(updated)
        out.flush()
        os.fsync(out.fileno())
    try:
        if tmp.read_bytes() != updated or regular(path).read_bytes() != raw:
            raise ValueError("Settings changed during startup")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    env = os.environ
    os.umask(0o077)
    start = int(env["TRIAL_START"])
    remaining(start, int(time.time()))
    root = Path(env["TRIAL_ROOT"])
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError("Use the absolute, physical trial directory")
    fs = subprocess.check_output(
        ["findmnt", "-nro", "UUID", "-T", str(root)], text=True).strip()
    if not fs or fs != env["TRIAL_FS_UUID"]:
        raise ValueError("Wrong filesystem")
    app = root / "ConvoProxy-3"
    binary = regular(app / "convoproxy")
    if hashlib.sha256(binary.read_bytes()).hexdigest() != env["BINARY_SHA256"]:
        raise ValueError("Unexpected executable")
    bypass(app / "var/settings.txt", {
        "ConvoProxy_ProxyTo_Streamer": env["RENDERER_UDN"],
        "ConvoProxy_ProxyTo": env["SERVER_UDN"],
        "ConvoProxy_ReplayGain": "disabled",
        "ConvoProxy_Resample_To": "0",
    })
    os.chdir(app)
    left = remaining(start, int(time.time()))
    os.execvp("timeout", ["timeout", "--foreground", "--kill-after=5",
                          str(left), "./convoproxy"])


if __name__ == "__main__":
    main()
