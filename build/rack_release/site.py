"""One data-driven selector for a local bundle and version-specific GitHub Pages."""
from html import escape
from html.parser import HTMLParser
import json
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

from .integrity import DESIGN_LICENSE, ORIGINAL, ReleaseError


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []
        self.ids = set()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if attrs.get("id"):
            self.ids.add(attrs["id"])
        for name in ("href", "src"):
            if attrs.get(name):
                self.links.append(attrs[name])


def check_links(html, members, directory, remote_base=None):
    parser = Links()
    parser.feed(html)
    for value in parser.links:
        if value in (ORIGINAL, DESIGN_LICENSE):
            continue
        parsed = urlsplit(value)
        if parsed.scheme == "data":
            continue
        if parsed.scheme or parsed.netloc:
            if not remote_base or not value.startswith(remote_base):
                raise ReleaseError("Unexpected external link: " + value)
            name = unquote(value.removeprefix(remote_base))
            if "assets/" + name not in members:
                raise ReleaseError("Missing release download: " + value)
        elif not parsed.path:
            if parsed.fragment and parsed.fragment not in parser.ids:
                raise ReleaseError("Missing page anchor: " + value)
        else:
            parts = list(PurePosixPath(directory).parts)
            for part in PurePosixPath(unquote(parsed.path)).parts:
                if part == "..":
                    if not parts:
                        raise ReleaseError("Escaping site link")
                    parts.pop()
                elif part != ".":
                    parts.append(part)
            if parsed.path.endswith('/'):
                parts.append('index.html')
            if "/".join(parts) not in members:
                raise ReleaseError("Missing site member: " + value)


def style_prefix():
    return '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Filament Rack configuration guide</title>
<style>body{margin:0;font:16px/1.5 system-ui,sans-serif;color:#243642;background:#f3f5f5}header{padding:36px 5vw;background:#173642;color:white}main{max-width:1400px;margin:auto;padding:28px 4vw}a{color:#286678}header a{color:#c4ebf0}h1{margin:0}.filters{display:flex;gap:15px;flex-wrap:wrap;margin:24px 0}label{display:grid;gap:4px}button,select{font:inherit;padding:8px;border:1px solid #b5c7cd;border-radius:5px;background:white;cursor:pointer}.gallery{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px}.kit,.extra{background:white;border:1px solid #dce5e7;border-radius:10px;overflow:hidden}.body,.extra{padding:18px}img{width:100%;display:block}.zoom{border:0;padding:0;width:100%}.download{display:inline-block;background:#286678;color:white;padding:10px;border-radius:5px}.note{padding:16px;background:#e4eef0;border-left:4px solid #438b9b;margin:20px 0}table{width:100%;border-collapse:collapse;font-size:13px}th,td{text-align:left;padding:7px;border-bottom:1px solid #ccdadd}code{overflow-wrap:anywhere;font-size:11px}li{overflow-wrap:anywhere}dialog{max-width:90vw;max-height:90vh;border:0}dialog img{max-height:78vh;object-fit:contain}.kit[hidden]{display:none}@media(max-width:1000px){.gallery{grid-template-columns:repeat(2,minmax(0,1fr))}}@media(max-width:640px){.gallery{grid-template-columns:1fr}}.extra code{display:block;max-height:90px;overflow:auto}
.boost{display:block;text-align:center;padding:1.15rem 5vw;background:#ffcf61;color:#213744;text-decoration:none}
.boost strong{display:block;font-size:clamp(1.3rem,2.4vw,2rem);line-height:1.2;margin-bottom:.3rem}
.boost span{text-decoration:underline;text-underline-offset:.15em}
.boost:hover,.boost:focus-visible{background:#ffdf92}
</style></head><body>'''
    # The rest is intentionally generated below from the same manifest for both URL mappings.
    

def render(manifest, online, notice=""):
    # Keep HTML generation in one function; html_page supplies the common style prefix.
    prefix = style_prefix() + '<!--' + notice + '-->'
    download = (f"https://github.com/{manifest['repository']}/releases/download/{manifest['version']}/" if online else "../assets/")
    data = {key: manifest[key] for key in ("version", "preset", "kits", "estimates", "meshes", "images", "profiles")}
    data["download_base"] = download
    cards = []
    for kit in manifest['kits']:
        ident = escape(kit['id'])
        cards.append(f'<article class="kit" data-id="{ident}" data-orientation="{kit["orientation"]}" data-style="{kit["style"]}" data-bays="{kit["bays"]}" data-assembly="{kit["assembly"]}"><button class="zoom"><img src="images/{ident}_overview.png" loading="lazy" alt="{ident}"></button><div class="body"><h3>{kit["bays"]} bay · {kit["orientation"]} · {kit["style"]}</h3><p>{kit["assembly"].replace("_"," ")} · M1</p><a class="download" href="{download}{ident}.zip" download>Download kit</a><div class="estimates"></div><details><summary>Included individual parts</summary><ul>' + ''.join(f'<li><a href="{download}{name}.stl">{name}</a></li>' for name in kit['members']) + '</ul></details></div></article>')
    extras = []
    for name, image in manifest['images'].items():
        if name.endswith('_overview'):
            continue
        title = name.removeprefix('filament_rack_overview_').replace('_',' ')
        rows = [r for r in manifest['estimates'].values() if r.get('label_example') == name]
        text = '<br>'.join(f'{r["reinforcement"]} / {r["profile"]}: ' + (f'{r["grams"]:.1f} g · {round(r["seconds"]/60)} min' if r['status']=='sliced' else 'Placement unavailable') for r in rows)
        extras.append(f'<article class="extra"><button class="zoom"><img src="images/{name}.png" loading="lazy" alt="{title}"></button><h3>{title}</h3><p>{text}</p><details><summary>Exact illustrated parameters</summary><code>{escape(json.dumps(image["parameters"],sort_keys=True))}</code></details></article>')
    sliced = sum(r['status']=='sliced' for r in manifest['estimates'].values())
    controls = ''.join(f'<label>{title}<select id="{key}"><option value="">All</option>' + ''.join(f'<option value="{v}">{v}</option>' for v in sorted({str(k[key]) for k in manifest['kits']})) + '</select></label>' for key,title in [('orientation','Storage direction'),('style','Edges'),('bays','Bays'),('assembly','Joining method')])
    payload=json.dumps(data,sort_keys=True,ensure_ascii=False).replace('<','\\u003c')
    return prefix + f'''<header><h1>Filament Rack</h1><p>{manifest['version']} · {manifest['preset']}</p><a href="{download}filament_rack_source.zip">OpenSCAD source and dependencies</a> · <a href="#catalog">Choose a kit</a> · <a href="#features">Model features</a></header>
<a class="boost" href="{ORIGINAL}"><strong>Like this design? <span>Boost GraysonTidbury on MakerWorld</span></strong>
Grayson designed the original rack and did most of the work!</a><main>
<section id="comparison"><h2>Compare filament and print time</h2><div id="optimum"></div><p>{sliced} actual slices; {len(manifest['estimates'])-sliced} configurations without a placement under the declared printer reservations.</p></section>
<div class="note">M1 uses local perimeter-inducing channels and one nominal wall. Plain uses two walls. Strength is not measured by slicing. All estimates use PETG Basic, X1C 0.4 mm, 5% gyroid, 40/60/80 mm/s outer/inner/infill limits, 245/255°C nozzle, 70°C Engineering Plate, supports off and brim off. Minimal: 0.25 mm, 2 top layers (3 for Bottom/Single), 3 bottom layers. Fuller: 0.2 mm, 5 top layers, minimum 1 mm, 3 bottom layers. Estimates are per complete body, excluding clips. Runtime calibration clearance and adhesion need a separate print review; these are not printer jobs.</div>
<section id="catalog"><h2>Choose how to assemble your storage</h2><p>Separate clips retain both end frames and permit rearrangement. Shared-wall glue kits save a frame at each join; their lips align the parts for gluing. Full-frame glue kits retain both frames. Fuse 1–3 bays without connectors between internal bays.</p>
<p>Bottom / Middle / Top choose stacking connectors. Single has neither. For horizontal storage these become right / interior / left columns, with Single for one column; stack lean is zero. Shared-frame and fused layouts have different pitch from separate full-frame blocks: keep mating divider/connector positions compatible across a stack.</p>
<div class="filters">{controls}<label>Part position<select id="role"><option value="middle">Middle / interior</option><option value="bottom">Bottom / right</option><option value="top">Top / left</option><option value="single">Single</option></select></label><button id="reset">Show all</button></div><p id="count"></p><div class="gallery">{''.join(cards)}</div></section>
<section id="features"><h2>Edges, labels and reinforcement</h2><p>The images below explain optional model features. Orange cutaway areas are removed material, not extra solid ribs. Download kits have labels off; one label recess per bay is configurable in the source. Label estimates use complete bodies with the exact illustrated dimensions, never the cropped presentation mesh. Custom sizes require a new slice. M2 has an illustration only.</p><div class="gallery">{''.join(extras)}</div></section>
<footer>Parametric adaptation by Roel Vanhout of <a href="{ORIGINAL}">Perfect Filament Storage by GraysonTidbury</a>. Design and STLs under <a href="{DESIGN_LICENSE}">CC BY-NC 4.0</a>. Website code under MIT.</footer></main><dialog id="lightbox"><button id="close">Close</button><img id="large" alt="Enlarged model"></dialog><script>const data={payload};</script>''' + '''<script>
function duration(s){let m=Math.round(s/60);return `${Math.floor(m/60)}h ${String(m%60).padStart(2,'0')}m`;}
function cell(row){return !row?'Missing estimate':row.status!=='sliced'?'Unavailable: printer reservation':`${row.grams.toFixed(1)} g · ${duration(row.seconds)}`;}
function refresh(){let n=0;const role=document.querySelector('#role').value;for(const card of document.querySelectorAll('.kit')){card.hidden=['orientation','style','bays','assembly'].some(k=>document.getElementById(k).value&&card.dataset[k]!==document.getElementById(k).value);if(!card.hidden)n++;const kit=data.kits.find(k=>k.id===card.dataset.id);let h='<table><caption>One '+role+' body per column</caption><tr><th>Recipe</th>'+kit.layouts.map(l=>'<th>'+l+'</th>').join('')+'</tr>';for(const p of Object.keys(data.profiles))for(const r of ['m1','plain']){h+='<tr><th>'+p+' · '+(r==='m1'?'M1 / 1 wall':'Plain / 2 walls')+'</th>';for(const l of kit.layouts){const row=Object.values(data.estimates).find(v=>!v.label_example&&v.orientation===kit.orientation&&v.edge_style===kit.style&&v.bays===kit.bays&&v.variant===role&&v.side_layout===l&&v.reinforcement===r&&v.profile===p);h+='<td>'+cell(row)+'</td>';}h+='</tr>';}card.querySelector('.estimates').innerHTML=h+'</table>';}document.getElementById('count').textContent=n+' of '+data.kits.length+' kits';}
for(const e of document.querySelectorAll('select'))e.addEventListener('change',refresh);document.getElementById('reset').onclick=()=>{for(const k of ['orientation','style','bays','assembly'])document.getElementById(k).value='';refresh();};for(const b of document.querySelectorAll('.zoom'))b.onclick=()=>{document.getElementById('large').src=b.querySelector('img').src;document.getElementById('lightbox').showModal();};document.getElementById('close').onclick=()=>document.getElementById('lightbox').close();
const candidates=Object.values(data.estimates).filter(r=>r.status==='sliced'&&r.variant==='middle'&&r.side_layout==='standalone'&&r.orientation==='vertical'&&r.edge_style==='round'&&!r.label_example);let summary='See the configuration tables below.';if(candidates.length){let light=candidates.reduce((a,b)=>a.grams/a.bays<b.grams/b.bays?a:b),fast=candidates.reduce((a,b)=>a.seconds/a.bays<b.seconds/b.bays?a:b),reference=candidates.find(r=>r.bays===1&&r.reinforcement==='plain'&&r.profile==='fuller');summary=`Rounded vertical Middle example: least filament ${ (light.grams/light.bays).toFixed(1)} g/bay; fastest ${duration(fast.seconds/fast.bays)}/bay.`;if(reference)summary+=` ${Math.round(100*(1-light.grams/light.bays/reference.grams))}% less filament than separate one-bay Plain/Fuller bodies. These are optima within this example, not strength rankings.`;}document.getElementById('optimum').textContent=summary;refresh();
</script></body></html>'''
