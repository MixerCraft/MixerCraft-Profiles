#!/usr/bin/env python3
"""Build MixerCraft profile metadata, index and gallery. Python 3.8+, no dependencies.

  python scripts/build_index.py --write-metadata
  python scripts/build_index.py --check-metadata
  python scripts/build_index.py --out site

Missing or blank authors default to 'MixerCraft'. Existing named authors are preserved.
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

ROOT = Path(os.environ.get('PROFILES_ROOT') or Path(__file__).resolve().parent.parent).resolve()
PROFILES, IMG, META = ROOT / 'profiles', ROOT / 'img', ROOT / 'metadata'
IMAGE_EXT = ('.png', '.jpg', '.jpeg', '.webp')
MANUFACTURERS = ['Teenage Engineering', 'Akai Professional', 'Native Instruments', 'Behringer', 'Worlde', 'Akai', 'Korg', 'iCON']
INDEX_FORMAT, INDEX_VERSION = 'mixercraft-profile-index', 1
DEFAULT_AUTHOR = 'MixerCraft'


def find_image(stem):
    if not IMG.is_dir():
        return None
    matches = sorted((p for p in IMG.iterdir() if p.is_file() and p.stem.casefold() == stem.casefold()
                      and p.suffix.casefold() in IMAGE_EXT), key=lambda p: p.name)
    if len(matches) > 1:
        raise ValueError('Multiple images match profile {!r}: {}'.format(stem, ', '.join(p.name for p in matches)))
    return matches[0] if matches else None


def split_name(name):
    for maker in MANUFACTURERS:
        if name.casefold().startswith(maker.casefold() + ' '):
            return maker, name[len(maker) + 1:].strip()
    first, sep, rest = name.partition(' ')
    return first, rest if sep else name


def summarise(data):
    controls, groups = data.get('controls', {}), data.get('groups', {})
    faders = [c for c in controls.values() if c.get('type') == 'input-fader']
    buttons = [c for c in controls.values() if c.get('type') == 'input-button']
    outputs = [c for c in controls.values() if c.get('type') == 'output']
    features = []
    if any(isinstance(c.get('delta'), dict) and c['delta'] for c in faders):
        features.append('endless encoders')
    if any(str(c.get('command', '')).lower().startswith('pitch') for c in faders):
        features.append('pitch-bend faders')
    if any(str(c.get('command', '')).lower().startswith('pitch') for c in outputs):
        features.append('motor faders')
    if any(g.get('meters') for g in groups.values()):
        features.append('level meters')
    if outputs or any(c.get('automaticIndicator') for c in buttons):
        features.append('LED feedback')
    if any(c.get('velocitySensitive') for c in buttons):
        features.append('velocity pads')
    return dict(groups=len(groups), faders=len(faders), buttons=len(buttons), indicators=len(outputs), features=features)


def validate_profile(path, data):
    if not isinstance(data, dict):
        raise ValueError('{}: top-level JSON must be an object'.format(path))
    for key in ('controls', 'groups'):
        member = data.get(key, {})
        if not isinstance(member, dict) or any(not isinstance(v, dict) for v in member.values()):
            raise ValueError('{}: {} must be an object containing objects'.format(path, key))


def starter_metadata(stem, data):
    maker, model = split_name(stem)
    s = summarise(data)
    bits = ["{} mixer group{}".format(s['groups'], '' if s['groups'] == 1 else 's')]
    if s['faders']:
        bits.append("{} fader/knob control{}".format(s['faders'], '' if s['faders'] == 1 else 's'))
    if s['buttons']:
        bits.append("{} button{}".format(s['buttons'], '' if s['buttons'] == 1 else 's'))
    desc = 'Profile for the {} {}: {}.'.format(maker, model, ', '.join(bits))
    if s['features']:
        desc += ' Supports ' + ', '.join(s['features']) + '.'
    return dict(manufacturer=maker, model=model, author=DEFAULT_AUTHOR,
                description=desc, version='1.0.0', tags=[maker.lower()] + [f.lower() for f in s['features']])


def normalise_author(value):
    return value.strip() if isinstance(value, str) and value.strip() else DEFAULT_AUTHOR


def wanted_metadata(stem, data, existing):
    image = find_image(stem)
    out = starter_metadata(stem, data)
    if isinstance(existing, dict):
        out.update({k: v for k, v in existing.items() if k not in ('name', 'image')})
    out['author'] = normalise_author(out.get('author'))
    return dict(name=stem, image='img/' + image.name if image else None, **out)


def load_profiles():
    if not PROFILES.is_dir():
        raise ValueError('Missing profiles directory: {}'.format(PROFILES))
    result = []
    for path in sorted(PROFILES.glob('*.json')):
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError) as exc:
            raise ValueError('{}: invalid JSON: {}'.format(path, exc)) from exc
        validate_profile(path, data)
        result.append((path, data))
    return result


def read_json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def write_json(path, obj):
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')


def validate_metadata(path, obj):
    if not isinstance(obj, dict):
        raise ValueError('{}: metadata must be a JSON object'.format(path))
    for k in ('name', 'manufacturer', 'model', 'author', 'description', 'version'):
        if not isinstance(obj.get(k), str) or not obj[k].strip():
            raise ValueError('{}: {} must be a non-empty string'.format(path, k))
    if not isinstance(obj.get('tags'), list) or any(not isinstance(t, str) for t in obj['tags']):
        raise ValueError('{}: tags must be a list of strings'.format(path))
    if obj.get('image') is not None and not isinstance(obj['image'], str):
        raise ValueError('{}: image must be a string or null'.format(path))


def write_metadata():
    META.mkdir(parents=True, exist_ok=True)
    changed = 0
    for path, data in load_profiles():
        target = META / (path.stem + '.json')
        current = read_json(target)
        new = wanted_metadata(path.stem, data, current)
        validate_metadata(target, new)
        if current != new:
            write_json(target, new)
            changed += 1
            print('  wrote metadata/{}'.format(target.name))
    print('metadata: {} file(s) written'.format(changed))


def check_metadata():
    problems = []
    for path, data in load_profiles():
        target = META / (path.stem + '.json')
        current = read_json(target)
        if current is None:
            problems.append('metadata/{} is missing or invalid JSON'.format(target.name))
            continue
        try:
            validate_metadata(target, current)
        except ValueError as exc:
            problems.append(str(exc))
        if current != wanted_metadata(path.stem, data, current):
            problems.append('metadata/{} is out of date (name, image or author)'.format(target.name))
    for problem in problems:
        print('error: ' + problem, file=sys.stderr)
    if problems:
        print('run: python scripts/build_index.py --write-metadata', file=sys.stderr)
        return 1
    print('metadata is up to date')
    return 0


def build_entries():
    entries = []
    for path, data in load_profiles():
        stem = path.stem
        target = META / (stem + '.json')
        stored = read_json(target)
        meta = wanted_metadata(stem, data, stored)
        validate_metadata(target, meta)
        image = find_image(stem)
        raw = path.read_bytes()
        entries.append(dict(name=stem, manufacturer=meta['manufacturer'], model=meta['model'],
                            author=meta['author'], description=meta['description'], version=meta['version'],
                            tags=meta['tags'], input=data.get('input'), output=data.get('output'),
                            preset=bool(data.get('preset')), file='profiles/' + path.name,
                            image='img/' + image.name if image else None, size=len(raw),
                            sha256=hashlib.sha256(raw).hexdigest(), **summarise(data)))
    entries.sort(key=lambda e: (e['manufacturer'].casefold(), e['model'].casefold()))
    return entries


def safe_output(path_string):
    path = Path(path_string).resolve()
    sources = (ROOT, PROFILES.resolve(), IMG.resolve(), META.resolve())
    if ROOT not in path.parents or any(path == p or path in p.parents for p in sources[1:]):
        raise ValueError('Unsafe output directory: {}'.format(path))
    if path in (Path('/'), Path.home().resolve()):
        raise ValueError('Unsafe output directory: {}'.format(path))
    return path


PAGE = r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>__TITLE__</title>
<style>
:root{color-scheme:light dark;--bg:#f6f6f8;--card:#fff;--fg:#1c1c22;--sub:#666672;--line:#dcdce4;--accent:#3563d9}
@media(prefers-color-scheme:dark){:root{--bg:#16161b;--card:#202027;--fg:#ececf2;--sub:#aaaabc;--line:#3b3b45;--accent:#7ea2ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.45 system-ui,sans-serif}
header,.bar,main,footer{max-width:1200px;margin:auto;padding:16px 20px}header{padding-top:28px;padding-bottom:0}h1{margin:0}header p,footer,.count,.stats,.maker{color:var(--sub)}
.bar{display:flex;flex-wrap:wrap;gap:10px;align-items:center}.bar input{flex:1 1 230px;min-width:0}input,select{font:inherit;padding:9px;border:1px solid var(--line);border-radius:8px;background:var(--card);color:var(--fg)}
.count{margin-left:auto}main{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,270px),1fr));gap:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:hidden;display:flex;flex-direction:column}
.pic{aspect-ratio:1;background:var(--bg);display:grid;place-items:center;color:var(--sub)}.pic img{width:100%;height:100%;object-fit:contain}
.body{padding:14px;display:flex;flex:1;flex-direction:column;gap:8px}h2{font-size:18px;margin:0}.maker{font-size:12px;text-transform:uppercase}
.ports{overflow-wrap:anywhere;font:12px monospace;color:var(--sub)}.stats,.desc,.author{font-size:13px}.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{border-radius:999px;background:var(--bg);padding:2px 9px;font-size:12px}.actions{margin-top:auto;display:flex;gap:8px;padding-top:6px}
a.btn{border:1px solid var(--line);color:var(--fg);padding:7px 12px;border-radius:8px;text-decoration:none}.btn.primary{color:white;background:#3563d9;border-color:#3563d9}
.empty{grid-column:1/-1;text-align:center;padding:32px;color:var(--sub)}
</style></head><body>
<header><h1>MixerCraft Profiles</h1><p>Device profiles for MixerCraft. Download a file and import it from <em>Profiles › Import</em>, or drop it on the MixerCraft window.</p></header>
<div class="bar"><input id="q" type="search" placeholder="Search by device, maker or feature" aria-label="Search"><select id="maker" aria-label="Manufacturer"><option value="">All manufacturers</option></select><span class="count" id="count"></span></div>
<main id="grid"></main><footer id="foot"></footer>
<script type="application/json" id="data">__DATA__</script>
<script>
(function(){
'use strict';
var index=JSON.parse(document.getElementById('data').textContent);
var grid=document.getElementById('grid'),q=document.getElementById('q'),maker=document.getElementById('maker');
function el(tag,cls,text){var e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;}
function plural(n,s){return n+' '+s+(n===1?'':'s');}
Array.from(new Set(index.profiles.map(function(p){return p.manufacturer;}))).sort().forEach(function(m){var o=el('option','',m);o.value=m;maker.appendChild(o);});
function card(p){
 var c=el('article','card'),pic=el('div','pic');
 if(p.image){var im=el('img');im.src=p.image;im.alt=p.name;im.loading='lazy';pic.appendChild(im);}else pic.appendChild(el('span','','No picture yet'));
 var b=el('div','body');b.appendChild(el('div','maker',p.manufacturer));b.appendChild(el('h2','',p.model||p.name));
 if(p.input)b.appendChild(el('div','ports','MIDI: '+p.input+(p.output&&p.output!==p.input?' / '+p.output:'')));
 b.appendChild(el('div','stats',[plural(p.groups,'group'),plural(p.faders,'fader/knob'),plural(p.buttons,'button')].join(' · ')));
 b.appendChild(el('div','author','Author: '+(p.author||'MixerCraft')));
 b.appendChild(el('div','stats','Version '+p.version));
 if(p.description)b.appendChild(el('div','desc',p.description));
 var chips=el('div','chips');(p.tags||[]).forEach(function(t){chips.appendChild(el('span','chip',t));});b.appendChild(chips);
 var a=el('div','actions'),d=el('a','btn primary','Download'),v=el('a','btn','View');d.href=p.file;d.setAttribute('download','');v.href=p.file;a.appendChild(d);a.appendChild(v);b.appendChild(a);
 c.appendChild(pic);c.appendChild(b);return c;
}
function render(){var term=q.value.trim().toLowerCase(),m=maker.value;
 var list=index.profiles.filter(function(p){return(!m||p.manufacturer===m)&&(!term||[p.name,p.manufacturer,p.model,p.description,p.input,p.author,(p.tags||[]).join(' ')].join(' ').toLowerCase().indexOf(term)!==-1);});
 grid.textContent='';list.forEach(function(p){grid.appendChild(card(p));});if(!list.length)grid.appendChild(el('div','empty','No profiles match your search.'));
 document.getElementById('count').textContent=plural(list.length,'profile');}
q.addEventListener('input',render);maker.addEventListener('change',render);render();
document.getElementById('foot').textContent='Generated '+index.generated+' · index format '+index.format+' v'+index.version+' · MIT licence';
})();
</script></body></html>'''


def build_site(out_dir):
    out = safe_output(out_dir)
    # Perform potentially failing input validation before touching existing site output.
    entries = build_entries()
    source_epoch = os.environ.get('SOURCE_DATE_EPOCH')
    stamp = (datetime.datetime.fromtimestamp(int(source_epoch), datetime.timezone.utc)
             if source_epoch is not None else datetime.datetime.now(datetime.timezone.utc))
    index = dict(format=INDEX_FORMAT, version=INDEX_VERSION,
                 generated=stamp.strftime('%Y-%m-%dT%H:%M:%SZ'), count=len(entries), profiles=entries)
    # Leave old output untouched until new content has been built successfully.
    staging = out.with_name(out.name + '.build-tmp')
    if staging.exists():
        raise ValueError('Temporary build directory already exists: {}'.format(staging))
    try:
        staging.mkdir(parents=True)
        shutil.copytree(PROFILES, staging / 'profiles')
        if IMG.is_dir():
            shutil.copytree(IMG, staging / 'img')
        write_json(staging / 'index.json', index)
        data = json.dumps(index, ensure_ascii=False).replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
        (staging / 'index.html').write_text(PAGE.replace('__DATA__', data).replace('__TITLE__', html.escape('MixerCraft Profiles')), encoding='utf-8')
        if out.exists():
            if not out.is_dir() or out.is_symlink():
                raise ValueError('Output path exists and is not a normal directory: {}'.format(out))
            if not (out / 'index.json').is_file():
                raise ValueError('Refusing to replace a directory without index.json: {}'.format(out))
            shutil.rmtree(out)
        staging.rename(out)
    finally:
        if staging.exists():
            shutil.rmtree(staging)
    print('site: {} profiles -> {}'.format(len(entries), out))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--write-metadata', action='store_true')
    parser.add_argument('--check-metadata', action='store_true')
    parser.add_argument('--out', help='Build gallery into this folder')
    args = parser.parse_args()
    if not (args.write_metadata or args.check_metadata or args.out):
        parser.print_help()
        return 2
    try:
        if args.write_metadata:
            write_metadata()
        if args.check_metadata and check_metadata():
            return 1
        if args.out:
            build_site(args.out)
        return 0
    except (ValueError, OSError, OverflowError) as exc:
        print('error: {}'.format(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
