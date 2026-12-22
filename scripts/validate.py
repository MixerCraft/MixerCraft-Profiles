#!/usr/bin/env python3
"""Checks every profile in profiles/ (and its image and metadata). No dependencies, Python 3.8+.

    python scripts/validate.py

Exit code 1 if anything is wrong. In GitHub Actions, problems are shown as annotations on the files.

Errors (must fix): the file is not valid JSON or not shaped like a profile, the name does not match the
file name, a reference points at a control that does not exist, a control uses an unknown command or an
out-of-range value, there are no groups, or a profile has no image. Warnings (should fix): no input/output
port names, `preset` is false, an unusual image size, metadata of the wrong type.

For the deeper checks MixerCraft itself performs (every fader reachable, export/import round trip, shared
MIDI addresses), build MixerCraft's `profile-check` tool and run it on the same folder.
"""
import json
import os
import struct
import sys
from pathlib import Path

# PROFILES_ROOT lets the tests point the checks at a temporary copy.
ROOT = Path(os.environ.get("PROFILES_ROOT") or Path(__file__).resolve().parent.parent)
PROFILES, IMG, META = ROOT / "profiles", ROOT / "img", ROOT / "metadata"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")

CONTROL_TYPES = {"input-fader", "input-button", "output"}
COMMANDS = {"cc", "noteon", "noteoff", "note", "pitch", "pitchbend", "channel aftertouch", "aftertouch"}
# role lists in a group -> which kind of control they may hold
ROLE_LISTS = {
    "faders": "fader",
    "mute": "button",
    "assign": "button",
    "run": "button",
    "indicators": "indicator",
    "meters": "indicator",
    "muteIndicators": "indicator",
    "assignIndicators": "indicator",
    "runIndicators": "indicator",
}
MAX_PROFILE_BYTES = 300 * 1024
MAX_IMAGE_BYTES = 2 * 1024 * 1024
GITHUB = os.environ.get("GITHUB_ACTIONS") == "true"


class Findings:
    def __init__(self):
        self.errors = 0
        self.warnings = 0

    def _emit(self, level, path, msg):
        rel = path.relative_to(ROOT).as_posix() if path else ""
        if GITHUB:
            print(f"::{level} file={rel}::{msg}")
        else:
            print(f"  {level}: {msg}" if not path else f"  {level}: {msg}")

    def error(self, path, msg):
        self.errors += 1
        self._emit("error", path, msg)

    def warn(self, path, msg):
        self.warnings += 1
        self._emit("warning", path, msg)


def kind_of(control):
    t = control.get("type")
    if t == "input-fader":
        return "fader"
    if t == "input-button":
        return "button"
    return "indicator" if t == "output" else None


def is_int(v, lo=None, hi=None):
    return isinstance(v, int) and not isinstance(v, bool) and (lo is None or v >= lo) and (hi is None or v <= hi)


def png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", head[16:24])


def check_profile(path, f):
    stem = path.stem
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        f.error(path, f"not valid JSON: {e.msg} (line {e.lineno}, column {e.colno})")
        return None
    except UnicodeDecodeError:
        f.error(path, "not valid UTF-8 text")
        return None
    if path.stat().st_size > MAX_PROFILE_BYTES:
        f.error(path, f"larger than {MAX_PROFILE_BYTES // 1024} KB")
    if not isinstance(data, dict):
        f.error(path, "the top level must be a JSON object")
        return None

    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        f.error(path, "`name` is missing")
    elif name != stem:
        f.error(path, f"`name` is “{name}” but the file is “{path.name}”; they must match exactly")
    for key in ("input", "output"):
        if not isinstance(data.get(key), str) or not data.get(key):
            f.warn(path, f"no `{key}` port name, so MixerCraft cannot connect or drive LEDs automatically")
    if data.get("preset") is not True:
        f.warn(path, "`preset` is not true; library profiles should be marked as presets")

    controls, groups = data.get("controls"), data.get("groups")
    if not isinstance(controls, dict) or not controls:
        f.error(path, "`controls` must be a non-empty object")
        return None
    if not isinstance(groups, dict) or not groups:
        f.error(path, "the profile has no groups")
        return None

    for cid, c in controls.items():
        label = f"control “{c.get('name', cid)}”" if isinstance(c, dict) else f"control {cid}"
        if not isinstance(c, dict):
            f.error(path, f"{label} must be an object")
            continue
        if c.get("type") not in CONTROL_TYPES:
            f.error(path, f"{label}: `type` must be one of {sorted(CONTROL_TYPES)}")
        if not isinstance(c.get("name"), str) or not c.get("name"):
            f.error(path, f"{label}: `name` is missing")
        cmd = c.get("command")
        if cmd is not None and (not isinstance(cmd, str) or cmd.lower().replace("_", " ").replace("-", " ") not in COMMANDS):
            f.error(path, f"{label}: unknown `command` “{cmd}”")
        if "control" in c and not is_int(c["control"], 0, 127):
            f.error(path, f"{label}: `control` must be a whole number from 0 to 127")
        if "channel" in c and not is_int(c["channel"], 0, 15):
            f.error(path, f"{label}: `channel` must be a whole number from 0 to 15 (it is 0-based)")
        for k in ("minValue", "maxValue"):
            if k in c and not is_int(c[k], 0, 16383):
                f.error(path, f"{label}: `{k}` must be a whole number from 0 to 16383")
        if "pushValue" in c and not is_int(c["pushValue"], 0, 127):
            f.error(path, f"{label}: `pushValue` must be a whole number from 0 to 127")
        delta = c.get("delta")
        if delta is not None:
            if not isinstance(delta, dict):
                f.error(path, f"{label}: `delta` must be an object")
            elif delta and not (is_int(delta.get("up"), 0, 127) and is_int(delta.get("down"), 0, 127)):
                f.error(path, f"{label}: `delta` needs whole-number `up` and `down` values (0 to 127)")

    for gid, g in groups.items():
        label = f"group “{g.get('name', gid)}”" if isinstance(g, dict) else f"group {gid}"
        if not isinstance(g, dict):
            f.error(path, f"{label} must be an object")
            continue
        if not isinstance(g.get("name"), str) or not g.get("name"):
            f.error(path, f"{label}: `name` is missing")
        for role, want in ROLE_LISTS.items():
            refs = g.get(role, [])
            if not isinstance(refs, list):
                f.error(path, f"{label}: `{role}` must be a list")
                continue
            for ref in refs:
                target = controls.get(ref)
                if target is None:
                    f.error(path, f"{label}: `{role}` refers to a control that does not exist ({ref})")
                    continue
                kind = kind_of(target)
                # A button with "automaticIndicator" may light itself, so it is a valid indicator.
                ok = kind == want or (want == "indicator" and kind == "button" and target.get("automaticIndicator") is True)
                if not ok:
                    f.error(path, f"{label}: `{role}` holds “{target.get('name', ref)}”, which is a {kind}, not a {want}")
    return data


def check_image(stem, f):
    found = [IMG / f"{stem}{e}" for e in IMAGE_EXT if (IMG / f"{stem}{e}").is_file()]
    if not found:
        f.error(PROFILES / f"{stem}.json", f"no image: add img/{stem}.png (same name as the profile)")
        return
    img = found[0]
    if img.stat().st_size > MAX_IMAGE_BYTES:
        f.warn(img, f"larger than {MAX_IMAGE_BYTES // 1024 // 1024} MB; please compress it")
    if img.suffix.lower() == ".png":
        size = png_size(img)
        if size is None:
            f.error(img, "not a valid PNG file")
        elif min(size) < 300 or max(size) > 1600:
            f.warn(img, f"{size[0]}x{size[1]} pixels; 500x500 to 1000x1000 works best")


def check_metadata(path, f):
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        f.error(path, f"not valid JSON: {e.msg} (line {e.lineno})")
        return
    for key in ("manufacturer", "model", "author", "description", "version"):
        if key in meta and not isinstance(meta[key], str):
            f.warn(path, f"`{key}` should be text")
    if "tags" in meta and not (isinstance(meta["tags"], list) and all(isinstance(t, str) for t in meta["tags"])):
        f.warn(path, "`tags` should be a list of text")


def main():
    f = Findings()
    files = sorted(PROFILES.glob("*.json"))
    if not files:
        print("no profiles found in profiles/")
        return 1
    seen = {}
    for path in files:
        print(path.name)
        data = check_profile(path, f)
        if data is None:
            continue
        low = path.stem.lower()
        if low in seen:
            f.error(path, f"another profile differs from this one only by capitals: {seen[low]}")
        seen[low] = path.name
        check_image(path.stem, f)
        meta = META / f"{path.stem}.json"
        if meta.is_file():
            check_metadata(meta, f)
    # Images and metadata with no profile are almost always a typo in the name.
    names = {p.stem for p in files}
    for img in sorted(IMG.glob("*")):
        if img.suffix.lower() in IMAGE_EXT and img.stem not in names:
            f.error(img, f"no profile named “{img.stem}” (the image must have the same name as its profile)")
    for meta in sorted(META.glob("*.json")) if META.is_dir() else []:
        if meta.stem not in names:
            f.error(meta, f"no profile named “{meta.stem}”")
    print(f"\n{len(files)} profiles checked: {f.errors} error(s), {f.warnings} warning(s)")
    return 1 if f.errors else 0


if __name__ == "__main__":
    sys.exit(main())
