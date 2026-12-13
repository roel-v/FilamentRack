"""One data-driven selector for a local bundle and version-specific GitHub Pages."""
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


METHODS = {
    'clips': ('Removable clips', 'Keep both walls. Snap a clip over each pair of adjoining frames.'),
    'shared_wall': ('Glue · shared wall', 'The next block uses the previous wall. Saves space and filament.'),
    'full_frames': ('Glue · full frames', 'Keep both walls. Glue the blocks together using the tabs for alignment.'),
}


def joint(method):
    # A section through the joint. The colours match the exploded kit renders.
    shape = {
        'clips': '<path d="M66 38V12H110V38" fill="none" stroke="#203946" stroke-width="9"/>',
        'shared_wall': '<path fill="#dc8739" d="M79 33H95V21H160V53H95V43H79Z"/>',
        'full_frames': '<path fill="#dc8739" d="M79 33H95V10H112V65H95V43H79Z"/>',
    }[method]
    right = '' if method == 'shared_wall' else '<path fill="#dc8739" d="M94 10H112V65H94ZM110 29H161V47H110Z"/>'
    return f"""<svg viewBox="0 0 176 74" aria-hidden="true">
        <path fill="#378397" d="M15 29H65V10H83V65H65V47H15Z"/>{right}{shape}</svg>"""


def render(manifest, online, notice=""):
    version = manifest['version']
    prefix = f"https://github.com/{manifest['repository']}/releases/download/{version}/" if online else "../assets/"
    kits = manifest['kits']
    rows = manifest['estimates']
    dims = manifest['meshes'][kits[0]['members'][0]]['parameters']

    def select(key, title, labels):
        available = {str(k[key]) for k in kits}
        choices = []
        for value, label in labels.items():
            if value in available:
                selected = ' selected' if key == 'bays' and value == '2' else ''
                choices.append(f'<option value="{value}"{selected}>{label}</option>')
        return f'<label>{title}<select id="{key}">{"".join(choices)}</select></label>'

    controls = ''.join([
        select('orientation', 'Spool position', {'vertical': 'Upright', 'horizontal': 'Lying flat'}),
        select('bays', 'Bays per block', {'1': '1 spool', '2': '2 spools', '3': '3 spools'}),
        select('style', 'Edges', {'round': 'Rounded', 'chamfer': 'Chamfered'}),
    ])
    methods = ''.join(f"""<label class="joint"><input type="radio" name="assembly" value="{key}">
        {joint(key)}<strong>{title}</strong>{desc}</label>"""
        for key, (title, desc) in METHODS.items() if any(k['assembly'] == key for k in kits))
    cards = []
    data = []
    for k in kits:
        ident = k['id']
        parts = {}
        links = []
        for name in k['members']:
            params = manifest['meshes'][name]['parameters']
            is_clip = name == 'filament_rack_mw_clip'
            key = 'clip' if is_clip else params['variant'] + '_' + params['side_layout']
            title = key.replace('_', ' · ').title()
            parts[key] = {'name': name}
            if not is_clip:
                for profile in ('minimal', 'fuller'):
                    row = rows[name + '_' + profile]
                    parts[key][profile] = [row['grams'], row['seconds']] if row['status'] == 'sliced' else None
            links.append(f'<li><a href="{prefix}{name}.stl">{title}</a></li>')
        data.append(dict(id=ident, parts=parts, **{key: k[key] for key in ('orientation','style','bays','assembly')}))
        title = ('Upright' if k['orientation']=='vertical' else 'Flat') + f" · {k['bays']}-bay · " + (
            'Rounded' if k['style']=='round' else 'Chamfered')
        cards.append(f"""<article hidden class="kit" id="{ident}">
          <button class="zoom" aria-label="Enlarge joint example"><img loading="lazy"
          src="images/{ident}_overview.png" alt="Two blocks shown apart to illustrate the joint"></button>
          <p class="hint">Joint example · two blocks shown apart</p>
          <h3>{title}</h3>{METHODS[k['assembly']][0]}
          <a class="download" href="{prefix}{ident}.zip" download>Download kit · {len(parts)} STLs</a>
          <details><summary>All files in this kit</summary><ul>{''.join(links)}</ul></details></article>""")
    extras = []
    names = {
        'role_bottom': 'Bottom · slots above', 'role_middle': 'Middle · feet and slots',
        'role_top': 'Top · feet below', 'role_single': 'Single · no stacking connectors',
        'edge_chamfer': 'Chamfered edge', 'edge_round': 'Rounded edge',
        'reinforcement_m1': 'M1 · grooves at joints', 'reinforcement_m2': 'M2 · grooves across faces',
        'reinforcement_plain': 'Plain · no grooves', 'label_larger': 'Larger label',
        'label_backing': 'Label backing', 'label_recess': 'Recess for a label',
    }
    for name in manifest['images']:
        if name.endswith('_overview'):
            continue
        key = name.removeprefix('filament_rack_overview_')
        title = names.get(key)
        if not title:
            _, orientation, position = key.split('_')
            title = ('Upright' if orientation == 'vertical' else 'Flat') + ' · ' + (
                'no label' if position == 'none' else 'label on ' +
                ({'bottom':'right','top':'left'}[position] if orientation == 'horizontal' else position))
        extras.append(f'<figure><button class="zoom"><img loading="lazy" src="images/{name}.png" '
                      f'alt="{title}"></button><figcaption>{title}</figcaption></figure>')
    payload = json.dumps(dict(kits=data, base=prefix,
                              lean=max(m['parameters'].get('stack_lean', 0) for m in manifest['meshes'].values()),
                              dimensions={key:dims[key] for key in
        ('rack_width','rack_height','rack_depth','side_thickness')}), ensure_ascii=False).replace('<', r'\u003c')
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Filament Rack · Plan your rack and download STLs</title>
<style>{STYLE}</style></head><body><!--{notice}-->
<header><div class="wrap"><div><h1>Filament Rack</h1>
<p>Choose a layout for your spools and get a list of exactly what to print.</p>
<nav><a href="#catalog">Plan your rack</a> · <a href="#plan">Parts list</a> · <a href="#features">Customise</a> ·
<a href="{prefix}filament_rack_source.zip">Source ZIP</a></nav></div>
<div id="drawing" aria-live="polite"></div></div></header>
<a class="boost" href="{ORIGINAL}"><strong>Like this design? <u>Boost GraysonTidbury on MakerWorld</u></strong>
Grayson designed the original rack and did most of the work!</a>
<main class="wrap" id="catalog">
<h2>1. Choose your layout</h2>
<noscript>Enable JavaScript to calculate parts and select a kit.</noscript>
<p>One bay holds one spool. A block prints in one piece and has up to three bays.
Upright spools sit side by side. Flat spools sit above each other.</p>
<div class="controls">{controls}
<label>Blocks across<input id="cols" type="number" min="1" step="1" value="2"></label>
<label>Blocks high<input id="rows" type="number" min="1" step="1" value="3"></label></div>
<p id="size" role="status"></p>
<fieldset><legend>2. Join the blocks</legend>
<p id="direction"></p><div class="joints">{methods}</div></fieldset>
<section id="plan"><div><h2>3. What to print</h2>
<p id="summary" aria-live="polite"></p><div id="list"></div>
<p class="hint">The ZIP includes every position. Print only the files listed above, in the quantities shown.
The rack blocks print on their backs. Keep the orientation of the supplied STLs.</p>
<h3>How to assemble it</h3><ol id="steps"></ol>
<details id="settings"><summary>Filament, print time and slicer settings</summary>
<p>Estimates exclude clips and glue. Each block was sliced separately.
The totals include setup time for each print.</p><div id="totals"></div>
<p>Both profiles use the supplied M1 parts. Narrow grooves make the slicer add extra walls at the joints.</p>
<ul><li><b>Minimal</b> · 0.25 mm layers, two top layers (three for Bottom and Single).</li>
<li><b>Fuller</b> · 0.20 mm layers, five top layers at least 1 mm thick in total.</li></ul>
<p>Bambu X1 Carbon, 0.4 mm nozzle, PETG Basic, one wall, three bottom layers, 5% gyroid,
no supports or brim. Outer wall 40 mm/s, inner wall 60 mm/s, infill 80 mm/s.
Nozzle 245 °C on the first layer, then 255 °C. Engineering Plate at 70 °C.</p>
</details><p class="hint">Check bed clearance in your slicer and test the fit before printing multiples.
Load capacity has not been tested.</p></div>
<aside>{''.join(cards)}</aside></section>
<section id="features"><h2>Customise the rack</h2>
<p>Kits have no labels. For label recesses, other sizes or different reinforcement,
<a href="{prefix}filament_rack_source.zip">download the source and libraries</a>.
Open <code>models/filament_rack.scad</code> in OpenSCAD or <code>models/filament_rack.scadmaxx</code> in SCADMaxx.
Use the kit’s <code>parameters.json</code> to match its settings.</p>
<details><summary>See the parts, edges, label options and reinforcement</summary>
<p>The position examples show upright storage. Orange cutaways in the reinforcement views show where material is removed.
Plain and M2 are available in the source only.</p><div class="gallery">{''.join(extras)}</div></details></section>
<footer>Filament Rack {version} · Adapted by Roel Vanhout from <a href="{ORIGINAL}">Perfect Filament Storage by GraysonTidbury</a>.
Design and STLs under <a href="{DESIGN_LICENSE}">CC BY-NC 4.0</a>. Website code under MIT.</footer></main>
<dialog id="lightbox"><button id="close">Close</button><img id="large" alt=""></dialog>
<script>const data={payload};</script><script>{SCRIPT}</script></body></html>"""

STYLE = """
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;font:16px/1.5 system-ui,sans-serif;color:#173743;background:#f4f6f5}
.wrap{width:min(1120px,92%);margin:auto}
header{background:#123845;color:white}
header .wrap,#plan{display:grid;grid-template-columns:1.55fr 1fr;gap:4%;align-items:center;padding:24px 0}
h1,h2,h3,legend{line-height:1.18;letter-spacing:-.025em;margin:0}
h1{font-size:clamp(36px,5vw,62px)}
h2,legend{font-size:clamp(22px,3vw,29px);font-weight:730}
h3{margin:18px 0 8px}p{margin:10px 0 16px}
nav a{color:#d5f7ef}a{color:#09616b;text-underline-offset:.18em}
a:hover{text-decoration-thickness:2px}
#drawing{text-align:center;font-size:14px;color:#dcf4f0}
#drawing svg{display:block;width:100%;height:175px;margin-bottom:8px}
.boost{display:block;text-align:center;padding:15px 4vw;background:#ffcf61;color:#18323f;text-decoration:none}
.boost strong{display:block;font-size:clamp(19px,2.1vw,26px)}
.boost:hover{background:#ffde91}
#catalog{padding:34px 0}
.controls,.joints,.gallery{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px}
label{font-weight:650;display:block}
input,select,button{font:inherit;color:inherit;cursor:pointer}
input[type=number],select{width:100%;display:block;padding:10px;font-weight:450;margin-top:6px;border:1px solid #879fa1;border-radius:6px;background:white}
input[type=number]{cursor:text}
#size{padding:13px 18px;background:#dceeea;border-radius:7px;margin:17px 0 28px}
fieldset{padding:0;border:0;margin:0;min-width:0}legend{padding:0}
.joints,.gallery{grid-template-columns:repeat(3,minmax(0,1fr))}
.joint,.kit,figure{padding:16px;border:1px solid #ccd9d8;background:white;border-radius:12px;margin:0}
.joint{cursor:pointer;position:relative;font-size:15px;font-weight:400}
.joint:has(:checked){outline:2px solid #057066;background:#effbf7}
.joint:hover{border-color:#057066}
.joint svg{height:60px;display:block;margin:auto}
.joint strong{display:block;margin:6px 0;font-size:18px}
input[type=radio]{position:absolute;accent-color:#057066;width:19px;height:19px}
#plan{align-items:start;gap:28px;padding-top:34px;grid-template-columns:minmax(0,1.55fr) minmax(0,1fr)}
.kit{text-align:center}.hint,footer{font-size:14px;color:#455f66}
.kit .hint{margin:4px 0}.kit ul{text-align:left}
img{width:100%;display:block}.zoom{padding:0;border:0;background:white;cursor:zoom-in;width:100%}
.download,button#close{background:#08655f;color:white;font-weight:650;border-radius:7px;display:block;text-decoration:none;padding:12px;margin-top:16px;border:0}
.download:hover{background:#12414a}
details{margin-top:16px}summary{cursor:pointer;color:#08655f;font-weight:650}
.part{display:grid;grid-template-columns:max-content minmax(0,1fr);gap:14px;align-items:center;padding:12px 0;border-top:1px solid #c7d7d4}
.part b{font-size:21px}.part a{font-weight:650}.part small{display:block;overflow-wrap:anywhere}
li{margin:5px 0}ol{padding-left:22px}
#settings{padding:14px;background:white;border-radius:8px}
#features,footer{padding:24px 0;border-top:1px solid #ccd9d8}
code{overflow-wrap:anywhere}figcaption{text-align:center}
dialog{max-width:92vw;max-height:92vh;border:none;border-radius:12px}dialog img{max-height:73vh;object-fit:contain}
button#close{margin:0 0 8px auto;padding:7px 15px}
@media(max-width:850px){.controls{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:690px){
header .wrap,#plan,.joints{grid-template-columns:minmax(0,1fr);gap:18px}
#drawing svg{height:116px}.controls,.gallery{grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}
.joint{padding:10px 12px 10px 42px}.joint svg{float:right;width:82px;height:48px}
.joint strong{margin:0;font-size:16px}.joint input{left:8px}figure{padding:7px}
}
"""

SCRIPT = r"""
const el = id => document.getElementById(id);
const names = {bottom:'Bottom', middle:'Middle', top:'Top', single:'Single',
               standalone:'Standalone', linked:'Linked', extension:'Extension', starter:'Starter'};
const capacity = n => n + (n===1?' spool':' spools');
const mm = value => Math.ceil(value - 1e-8);
const duration = seconds => {
  const minutes = Math.round(seconds/60);
  return Math.floor(minutes/60)+' h '+minutes%60+' min';
};

function draw(cols, rows, bays, vertical, clips, total) {
  const caption = capacity(total)+' · '+cols+(cols===1?' block':' blocks')+' across × '+rows+' high';
  if (rows*cols>120) {
    el('drawing').textContent=caption;
    return;
  }
  const w = vertical ? bays*39 : 110, h = vertical ? 110 : bays*39;
  const shapes = [];
  for(let y=0;y<rows;y++) for(let x=0;x<cols;x++){
    const first = vertical ? x===0 : y===rows-1;
    const colour = first || clips ? '#79c7cb' : '#f7b76f';
    shapes.push(`<g transform="translate(${x*(w+3)+2},${y*(h+3)+2})">
      <rect width="${w}" height="${h}" rx="4" fill="none" stroke="${colour}" stroke-width="3"/>`);
    for(let i=0;i<bays;i++){
      shapes.push(`<g transform="translate(${vertical?i*39:110},${vertical?0:i*39}) rotate(${vertical?0:90})">
        <rect x="7" y="6" width="25" height="98" rx="4" fill="#326072"/>
        <path d="M7 6V104M32 6V104" fill="none" stroke="#adced2" stroke-width="3"/>
        <path d="M10 40H29M10 48H29M10 56H29M10 64H29" stroke="#62909b" stroke-width="2"/>
      </g>`);
    }
    if(!first && clips) shapes.push(vertical
      ? '<rect x="-7" y="48" width="12" height="14" fill="#ffcf61"/>'
      : '<rect x="48" y="'+(h-5)+'" width="14" height="12" fill="#ffcf61"/>');
    shapes.push('</g>');
  }
  el('drawing').innerHTML=`<svg role="img" aria-label="Front view of the rack" viewBox="0 0 ${cols*(w+3)+1} ${rows*(h+3)+1}">${shapes.join('')}</svg>${caption}`;
}

function partsFor(kit, length, groups) {
  const counts = [];
  const roles = groups===1 ? [['single',1]] : [['bottom',1],['middle',groups-2],['top',1]];
  function add(key,label,count) {
    if(count>0) counts.push({key,label,count,...kit.parts[key]});
  }
  for(const [role,n] of roles) {
    const position = kit.orientation==='horizontal'
      ? {bottom:'Right',middle:'Interior',top:'Left',single:'Only column'}[role]+' ('+names[role]+')'
      : names[role];
    if(kit.assembly==='clips') add(role+'_standalone',position+' · Standalone',length*n);
    else {
      const next = kit.assembly==='shared_wall'?'extension':'linked';
      add(role+'_starter',position+' · Starter',n);
      add(role+'_'+next,position+' · '+names[next],(length-1)*n);
    }
  }
  if(kit.assembly==='clips') add('clip','Joining clip',(length-1)*groups);
  return counts;
}

function estimates(parts) {
  const blocks=parts.filter(p=>p.key!=='clip');
  const missing=blocks.filter(p=>!p.minimal || !p.fuller);
  if(missing.length) return '<p>Check bed clearance for '+missing.map(p=>p.label).join(', ')+
    '. These parts did not fit the X1C test layout with 28 mm left clear at the front. Slice them locally to estimate this rack.</p>';
  return ['minimal','fuller'].map(profile=>{
    const sum=i=>blocks.reduce((a,p)=>a+p.count*p[profile][i],0);
    return '<p><b>'+profile[0].toUpperCase()+profile.slice(1)+'</b> · '+Math.ceil(sum(0))+' g · '+duration(sum(1))+'</p>';
  }).join('');
}

function refresh() {
  const cols=el('cols').valueAsNumber, rows=el('rows').valueAsNumber;
  const vertical=el('orientation').value==='vertical', bays=Number(el('bays').value);
  const method=document.querySelector('[name=assembly]:checked').value;
  const clips=method==='clips', shared=method==='shared_wall';
  const unit=vertical?'row':'column', length=vertical?cols:rows, groups=vertical?rows:cols;
  const total=cols*rows*bays;
  const valid=[cols,rows].every(n=>Number.isSafeInteger(n)&&n>=1) && Number.isSafeInteger(total*1000);
  el('plan').hidden=!valid;
  el('direction').textContent=valid && length===1
    ? 'One block per '+unit+' needs no side joints. Choose Removable clips for a block with two closed ends. Leave the clips out.'
    : vertical?'Join blocks side by side in each row. Stack rows using the built-in feet and slots.'
    :'Join blocks from bottom to top in each column. Connect columns using the built-in feet and slots.';
  if(!valid) {
    el('size').textContent='Enter whole numbers of at least 1 for both dimensions.';
    el('drawing').textContent='';
    return;
  }
  const kit=data.kits.find(k=>k.orientation===el('orientation').value && k.bays===bays &&
    k.style===el('style').value && k.assembly===method);
  for(const k of data.kits) el(k.id).hidden=k!==kit;
  const parts=partsFor(kit,length,groups);
  draw(cols,rows,bays,vertical,clips,total);
  const d=data.dimensions;
  const span=length*(d.rack_width*bays-d.side_thickness*(bays-1))-(shared?(length-1)*d.side_thickness:0);
  // The rearward lean is cancelled between levels by the mating track offset.
  const angle=data.lean*Math.PI/180;
  const width=vertical?span:groups*d.rack_height;
  const height=vertical?(groups-1)*d.rack_height/Math.cos(angle)+d.rack_height*Math.cos(angle)+d.rack_depth*Math.sin(angle):span;
  const depth=vertical?d.rack_depth/Math.cos(angle)+d.rack_height*Math.sin(angle):d.rack_depth;
  el('size').innerHTML='<b>'+capacity(total)+'</b> · Approx. '+mm(width)+' mm wide × '+mm(height)+
    ' mm high × '+mm(depth)+' mm deep. Allow extra room for assembly. Each bay is '+
    (d.rack_width-2*d.side_thickness).toFixed(1)+' mm '+(vertical?'wide':'high')+' inside.';
  const count=cols*rows, clipCount=clips?(length-1)*groups:0;
  el('summary').textContent=count+(count===1?' block':' blocks')+(clipCount?' + '+clipCount+(clipCount===1?' clip':' clips'):' · No clips needed')+' · '+capacity(total);
  el('list').innerHTML=parts.map(p=>`<div class="part" data-key="${p.key}" data-count="${p.count}">
    <b>${p.count}×</b><div><a href="${data.base}${p.name}.stl" download>${p.label} ↓ STL</a><small>${p.name}.stl</small></div></div>`).join('');
  const steps=[];
  if(groups===1) steps.push('Use Single for the only '+unit+'. It has no stacking connectors.');
  else steps.push(vertical?'Build Bottom first and Top last.':'Facing the rack, put Bottom on the right and Top on the left.');
  if(groups>2) steps.push('Add '+(groups-2)+' Middle '+unit+(groups===3?'':'s')+' between them.');
  if(length===1) steps.push('Each '+unit+' is one piece. No glue or clips are needed.');
  else {
    const direction=vertical?'left to right':'bottom to top';
    if(clips) steps.push('In each '+unit+', join '+length+' Standalone blocks from '+direction+'. Fit one clip across each pair of neighbouring frames.');
    else steps.push('Work from '+direction+' in each '+unit+'. Start with one Starter (blue), then add '+
      (length-1)+' '+(shared?'Extension':'Linked')+' block'+(length===2?'':'s')+' (orange). Dry-fit the tabs in the recesses before gluing.');
  }
  if(groups>1) steps.push('Line up the dividers and slide the feet into the matching slots '+(vertical?'between rows.':'between columns.'));
  el('steps').innerHTML=steps.map(s=>'<li>'+s+'</li>').join('');
  el('totals').innerHTML=estimates(parts);
  if(parts.some(p=>p.key!=='clip'&&(!p.minimal || !p.fuller))) el('settings').open=true;
}
document.querySelector('[name=assembly]').checked=true;
for(const field of document.querySelectorAll('input,select')) field.addEventListener('input',refresh);
for(const button of document.querySelectorAll('.zoom')) button.onclick=()=>{
  const img=button.querySelector('img');
  el('large').src=img.src;
  el('large').alt=img.alt;
  el('lightbox').showModal();
};
el('close').onclick=()=>el('lightbox').close();
refresh();
"""
