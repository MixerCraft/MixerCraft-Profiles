#!/usr/bin/env python3
"""Builds the library's metadata, index and gallery site. No dependencies, Python 3.8+.

    python scripts/build_index.py --write-metadata     create/refresh metadata/<Name>.json
    python scripts/build_index.py --check-metadata     fail if any metadata is missing or out of date
    python scripts/build_index.py --out site           build site/ (index.json, index.html, profiles/, img/)

metadata/<Name>.json holds what the profile file cannot say about itself:

    name          the device / profile name              (always refreshed from the profile)
    image         path of the device picture             (always refreshed from img/)
    manufacturer  e.g. "Behringer"                       (written once, then yours to edit)
    model         e.g. "X-TOUCH MINI"                    (written once, then yours to edit)
    author        who made the profile                   (written empty, yours to fill in)
    description   one or two sentences                   (written once, then yours to edit)
    version       the profile's own version, "1.0.0"     (written once, then yours to bump)
    tags          short search words                     (written once, then yours to edit)

index.json is what MixerCraft's profile browser reads: one entry per profile with the metadata, the
device's port names, a summary of what the profile contains, and a SHA-256 of the file so downloads can
be verified.
"""
import argparse
import datetime
import hashlib
import html
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(os.environ.get("PROFILES_ROOT") or Path(__file__).resolve().parent.parent)
PROFILES, IMG, META = ROOT / "profiles", ROOT / "img", ROOT / "metadata"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
# Longest first, so "Akai Professional Fire" is Akai Professional, not Akai.
MANUFACTURERS = ["Teenage Engineering", "Akai Professional", "Behringer", "Worlde", "Akai", "Korg", "iCON"]
INDEX_FORMAT, INDEX_VERSION = "mixercraft-profile-index", 1


def find_image(stem):
    for ext in IMAGE_EXT:
        p = IMG / f"{stem}{ext}"
        if p.is_file():
            return p
    return None


def split_name(name):
    for m in MANUFACTURERS:
        if name.lower().startswith(m.lower() + " "):
            return m, name[len(m) + 1:].strip()
    first, _, rest = name.partition(" ")
    return first, rest or name


def summarise(data):
    controls = data.get("controls", {})
    groups = data.get("groups", {})
    faders = [c for c in controls.values() if c.get("type") == "input-fader"]
    buttons = [c for c in controls.values() if c.get("type") == "input-button"]
    outputs = [c for c in controls.values() if c.get("type") == "output"]
    features = []
    if any(isinstance(c.get("delta"), dict) and c["delta"] for c in faders):
        features.append("endless encoders")
    if any(str(c.get("command", "")).lower().startswith("pitch") for c in faders):
        features.append("pitch-bend faders")
    if any(str(c.get("command", "")).lower().startswith("pitch") for c in outputs):
        features.append("motor faders")
    if any(g.get("meters") for g in groups.values() if isinstance(g, dict)):
        features.append("level meters")
    if outputs or any(c.get("automaticIndicator") for c in buttons):
        features.append("LED feedback")
    if any(c.get("velocitySensitive") for c in buttons):
        features.append("velocity pads")
    return {
        "groups": len(groups),
        "faders": len(faders),
        "buttons": len(buttons),
        "indicators": len(outputs),
        "features": features,
    }


def starter_metadata(stem, data):
    maker, model = split_name(stem)
    s = summarise(data)
    bits = [f"{s['groups']} mixer group{'s' if s['groups'] != 1 else ''}"]
    if s["faders"]:
        bits.append(f"{s['faders']} fader/knob control{'s' if s['faders'] != 1 else ''}")
    if s["buttons"]:
        bits.append(f"{s['buttons']} button{'s' if s['buttons'] != 1 else ''}")
    desc = f"Profile for the {maker} {model}: " + ", ".join(bits) + "."
    if s["features"]:
        desc += " Supports " + ", ".join(s["features"]) + "."
    tags = [maker.lower()] + [f.lower() for f in s["features"]]
    return {"manufacturer": maker, "model": model, "author": "", "description": desc, "version": "1.0.0", "tags": tags}


def wanted_metadata(stem, data, existing):
    """The metadata file's content: derived fields refreshed, hand-edited fields kept."""
    img = find_image(stem)
    out = dict(starter_metadata(stem, data))
    out.update({k: v for k, v in (existing or {}).items() if k not in ("name", "image")})
    return {"name": stem, "image": f"img/{img.name}" if img else None, **out}


def load_profiles():
    out = []
    for path in sorted(PROFILES.glob("*.json")):
        out.append((path, json.loads(path.read_text(encoding="utf-8"))))
    return out


def read_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def write_metadata():
    META.mkdir(exist_ok=True)
    changed = 0
    for path, data in load_profiles():
        target = META / f"{path.stem}.json"
        new = wanted_metadata(path.stem, data, read_json(target))
        if read_json(target) != new:
            write_json(target, new)
            changed += 1
            print(f"  wrote metadata/{target.name}")
    print(f"metadata: {changed} file(s) written")


def check_metadata():
    stale = []
    for path, data in load_profiles():
        target = META / f"{path.stem}.json"
        have = read_json(target)
        if have is None:
            stale.append(f"metadata/{target.name} is missing")
        elif have != wanted_metadata(path.stem, data, have):
            stale.append(f"metadata/{target.name} is out of date (name or image)")
    for s in stale:
        print(f"error: {s}")
    if stale:
        print("run: python scripts/build_index.py --write-metadata")
        return 1
    print("metadata is up to date")
    return 0


def build_entries():
    entries = []
    for path, data in load_profiles():
        stem = path.stem
        meta = read_json(META / f"{stem}.json") or wanted_metadata(stem, data, None)
        img = find_image(stem)
        raw = path.read_bytes()
        entries.append({
            "name": stem,
            "manufacturer": meta.get("manufacturer", ""),
            "model": meta.get("model", ""),
            "author": meta.get("author", ""),
            "description": meta.get("description", ""),
            "version": meta.get("version", "1.0.0"),
            "tags": meta.get("tags", []),
            "input": data.get("input"),
            "output": data.get("output"),
            "preset": bool(data.get("preset")),
            "file": f"profiles/{path.name}",
            "image": f"img/{img.name}" if img else None,
            "size": len(raw),
            "sha256": hashlib.sha256(raw).hexdigest(),
            **summarise(data),
        })
    entries.sort(key=lambda e: (e["manufacturer"].lower(), e["model"].lower()))
    return entries


def build_site(out_dir):
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    shutil.copytree(PROFILES, out / "profiles")
    if IMG.is_dir():
        shutil.copytree(IMG, out / "img")
    entries = build_entries()
    stamp = datetime.datetime.fromtimestamp(int(os.environ.get("SOURCE_DATE_EPOCH", datetime.datetime.now(datetime.timezone.utc).timestamp())), datetime.timezone.utc)
    index = {"format": INDEX_FORMAT, "version": INDEX_VERSION, "generated": stamp.strftime("%Y-%m-%dT%H:%M:%SZ"), "count": len(entries), "profiles": entries}
    write_json(out / "index.json", index)
    # The page carries its own copy of the data, so it also works when opened straight from disk.
    data = json.dumps(index, ensure_ascii=False).replace("</", "<\\/")
    (out / "index.html").write_text(PAGE.replace("__DATA__", data).replace("__TITLE__", html.escape("MixerCraft Profiles")), encoding="utf-8")
    print(f"site: {len(entries)} profiles -> {out}/")


PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
  :root { color-scheme: light dark; --bg:#f6f6f8; --card:#fff; --text:#1c1c22; --muted:#666672; --line:#dcdce4; --accent:#3563d9; --chip:#e9ecf8; --tile:#eceef4; }
  @media (prefers-color-scheme: dark) { :root { --bg:#16161b; --card:#202027; --text:#ececf2; --muted:#9a9aa8; --line:#33333d; --accent:#7ea2ff; --chip:#2b2f45; --tile:#2a2a33; } }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--bg); color:var(--text); font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }
  header { padding:28px 20px 8px; max-width:1200px; margin:0 auto; }
  h1 { margin:0 0 4px; font-size:26px; } header p { margin:0; color:var(--muted); }
  .bar { max-width:1200px; margin:14px auto 6px; padding:0 20px; display:flex; flex-wrap:wrap; gap:10px; align-items:center; }
  input[type=search], select { padding:9px 12px; border:1px solid var(--line); border-radius:8px; background:var(--card); color:var(--text); font:inherit; }
  input[type=search] { flex:1 1 260px; min-width:200px; }
  .count { color:var(--muted); margin-left:auto; }
  main { max-width:1200px; margin:0 auto; padding:8px 20px 40px; display:grid; grid-template-columns:repeat(auto-fill,minmax(270px,1fr)); gap:16px; }
  .card { background:var(--card); border:1px solid var(--line); border-radius:12px; overflow:hidden; display:flex; flex-direction:column; }
  .pic { aspect-ratio:1/1; background:var(--tile); display:flex; align-items:center; justify-content:center; }
  .pic img { width:100%; height:100%; object-fit:contain; }
  .pic span { color:var(--muted); font-size:13px; }
  .body { padding:14px 14px 12px; display:flex; flex-direction:column; gap:8px; flex:1; }
  .maker { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.06em; }
  h2 { margin:0; font-size:18px; }
  .ports { font:12px ui-monospace,Consolas,monospace; color:var(--muted); word-break:break-word; }
  .stats { color:var(--muted); font-size:13px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; }
  .chip { background:var(--chip); border-radius:999px; padding:2px 9px; font-size:12px; }
  .desc { font-size:13.5px; }
  .actions { margin-top:auto; display:flex; gap:8px; padding-top:6px; }
  a.btn { text-decoration:none; padding:7px 12px; border-radius:8px; border:1px solid var(--line); color:var(--text); font-size:14px; }
  a.btn.primary { background:var(--accent); border-color:var(--accent); color:#fff; }
  .empty { grid-column:1/-1; text-align:center; color:var(--muted); padding:40px 0; }
  footer { max-width:1200px; margin:0 auto; padding:0 20px 30px; color:var(--muted); font-size:13px; }
</style>
</head>
<body>
<header>
  <h1>MixerCraft Profiles</h1>
  <p>Device profiles for MixerCraft. Download a file and import it from <em>Profiles &rsaquo; Import</em>, or drop it on the MixerCraft window.</p>
</header>
<div class="bar">
  <input id="q" type="search" placeholder="Search by device, maker or feature" aria-label="Search">
  <select id="maker" aria-label="Manufacturer"><option value="">All manufacturers</option></select>
  <span class="count" id="count"></span>
</div>
<main id="grid"></main>
<footer id="foot"></footer>
<script id="data" type="application/json">__DATA__</script>
<script>
(function () {
  var index = JSON.parse(document.getElementById('data').textContent);
  var grid = document.getElementById('grid'), q = document.getElementById('q'), maker = document.getElementById('maker');
  var makers = Array.from(new Set(index.profiles.map(function (p) { return p.manufacturer; }))).sort();
  makers.forEach(function (m) { var o = document.createElement('option'); o.value = m; o.textContent = m; maker.appendChild(o); });
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function plural(n, w) { return n + ' ' + w + (n === 1 ? '' : 's'); }
  function card(p) {
    var c = el('article', 'card'), pic = el('div', 'pic');
    if (p.image) { var i = document.createElement('img'); i.src = p.image; i.alt = p.name; i.loading = 'lazy'; pic.appendChild(i); } else { pic.appendChild(el('span', '', 'No picture yet')); }
    var b = el('div', 'body');
    b.appendChild(el('div', 'maker', p.manufacturer));
    b.appendChild(el('h2', '', p.model || p.name));
    if (p.input) b.appendChild(el('div', 'ports', 'MIDI: ' + p.input + (p.output && p.output !== p.input ? ' / ' + p.output : '')));
    b.appendChild(el('div', 'stats', [plural(p.groups, 'group'), plural(p.faders, 'fader/knob'), plural(p.buttons, 'button')].join(' · ')));
    if (p.description) b.appendChild(el('div', 'desc', p.description));
    var chips = el('div', 'chips'); (p.tags || []).forEach(function (t) { chips.appendChild(el('span', 'chip', t)); }); b.appendChild(chips);
    var a = el('div', 'actions'), d = el('a', 'btn primary', 'Download'); d.href = p.file; d.setAttribute('download', '');
    var v = el('a', 'btn', 'View'); v.href = p.file; a.appendChild(d); a.appendChild(v); b.appendChild(a);
    c.appendChild(pic); c.appendChild(b); return c;
  }
  function render() {
    var term = q.value.trim().toLowerCase(), m = maker.value;
    var list = index.profiles.filter(function (p) {
      if (m && p.manufacturer !== m) return false;
      if (!term) return true;
      return [p.name, p.manufacturer, p.model, p.description, p.input, (p.tags || []).join(' ')].join(' ').toLowerCase().indexOf(term) !== -1;
    });
    grid.textContent = '';
    list.forEach(function (p) { grid.appendChild(card(p)); });
    if (!list.length) grid.appendChild(el('div', 'empty', 'No profiles match your search.'));
    document.getElementById('count').textContent = plural(list.length, 'profile');
  }
  q.addEventListener('input', render); maker.addEventListener('change', render); render();
  document.getElementById('foot').textContent = 'Generated ' + index.generated + ' · index format ' + index.format + ' v' + index.version + ' · MIT licence';
})();
</script>
</body>
</html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--write-metadata", action="store_true")
    ap.add_argument("--check-metadata", action="store_true")
    ap.add_argument("--out", help="build the site into this folder")
    args = ap.parse_args()
    if not (args.write_metadata or args.check_metadata or args.out):
        ap.print_help()
        return 2
    if args.write_metadata:
        write_metadata()
    if args.check_metadata and check_metadata():
        return 1
    if args.out:
        build_site(args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
