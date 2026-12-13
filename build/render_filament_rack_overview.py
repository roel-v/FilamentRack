"""Render the actual kit combinations and build a self-contained visual guide."""
from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
from html import escape
import json
import os
from pathlib import Path
import subprocess
import shutil
import zipfile

from artifact_paths import output_directory, output_path, TEMPORARY_ROOT
from build_filament_rack_makerworld import KITS, Prebuild, ROLES
from build_scad import (BuildDeclaration, BuildSet, BuildSpecification, inventory_catalog,
                        openscad_literal, resolve_openscad, validate_build_declaration)

ROOT = Path(__file__).resolve().parents[1]
SCENE = ROOT / "models/filament_rack_overview.scad"
OUT = output_directory("filament-rack")
WORK = TEMPORARY_ROOT / "filament-rack-overview"
KIT_SELECTION = tuple(kit for kit in KITS if kit.reinforcement == "m1")


def picture(name: str, model: Prebuild, scene: str, assembly="clips") -> BuildSpecification:
    return BuildSpecification(name, "filament_rack_overview", "png",
                              model.specification.parameters + (("scene", scene),
                              ("orientation", model.orientation), ("assembly", assembly)))


KIT_IMAGES = tuple(picture(kit.artifact_id + "_overview",
    Prebuild(kit.orientation, kit.style, kit.bays, "single", "standalone", "m1"),
    "kit", kit.assembly) for kit in KIT_SELECTION)
ROLE_IMAGES = tuple(picture("filament_rack_overview_role_" + role,
    Prebuild("vertical", "round", 1, role, "standalone", "m1"), "role") for role in ROLES)
EDGE_IMAGES = tuple(picture("filament_rack_overview_edge_" + style,
    Prebuild("vertical", style, 1, "top", "standalone", "plain"), "edge")
    for style in ("round", "chamfer"))
MICRO_IMAGES = tuple(picture("filament_rack_overview_reinforcement_" + micro,
    Prebuild("vertical", "round", 1, "middle", "standalone", micro), "reinforcement")
    for micro in ("plain", "m1", "m2"))
def label_picture(name, orientation="vertical", position="bottom", scene="label", bays=3,
                  style="chamfer", label_width=50, label_height=12, face_height=20):
    base = picture("filament_rack_overview_label_" + name,
                   Prebuild(orientation, style, bays, "middle", "standalone", "m1"), scene)
    return BuildSpecification(base.name, base.output, base.artifact, base.parameters + (
        ("label_position", position), ("label_width", label_width),
        ("label_height", label_height), ("label_face_height", face_height),
        ("label_recess_depth", .6), ("label_face_thickness", 3)))


LABEL_STATES = tuple((orientation, position) for orientation in ("vertical", "horizontal")
                     for position in ("none", "bottom", "top"))
LABEL_IMAGES = tuple(label_picture(orientation + "_" + position, orientation, position)
                     for orientation, position in LABEL_STATES)
LABEL_DETAILS = (
    label_picture("recess", scene="label_detail", bays=1, style="round"),
    label_picture("backing", scene="label_section", bays=1),
    label_picture("larger", scene="label_detail", bays=1, label_width=60, label_height=18, face_height=26),
)
SPECIFICATIONS = KIT_IMAGES + ROLE_IMAGES + EDGE_IMAGES + MICRO_IMAGES + LABEL_IMAGES + LABEL_DETAILS
DECLARATION = BuildDeclaration(SCENE.as_posix(), SPECIFICATIONS,
    (BuildSet("overview", tuple(spec.name for spec in SPECIFICATIONS)),))


def geometry_fingerprint() -> str:
    from personal_runtime import DEPENDENCY_FILES
    sources = [SCENE, *sorted((ROOT / "models/lib/filament-rack").glob("*.scad"))]
    digest = hashlib.sha256()
    for source in sources:
        digest.update(source.relative_to(ROOT).as_posix().encode())
        digest.update(source.read_bytes())
    for name, path in sorted(DEPENDENCY_FILES.items()):
        digest.update(name.encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def render(spec: BuildSpecification, executable: Path, fingerprint: str, reuse: bool,
           render_settings: dict | None = None) -> Path:
    settings = render_settings or {"projection": "orthographic", "camera": "0,0,0,64,0,28,1000",
                                   "size": [1200, 920], "colorscheme": "Tomorrow"}
    if settings['projection'] not in ('orthographic', 'perspective'):
        raise ValueError('Unknown render projection')
    target = output_path(OUT, spec.artifact_id, "png")
    receipt = output_path(WORK, spec.artifact_id, "json")
    command = [str(executable), "--backend", "Manifold", "--render", "--summary", "all",
               "--viewall", "--autocenter", "--projection", "o" if settings['projection']=='orthographic' else "p",
               "--colorscheme", settings['colorscheme'], "--camera", settings['camera'],
               "--imgsize", ','.join(str(value) for value in settings['size']),
               "-D", '$content_selected="filament_rack_overview"', "-o", str(target)]
    for key, value in spec.parameters:
        command += ["-D", f"{key}={openscad_literal(value)}"]
    command.append(str(SCENE))
    identity = {"geometry_sha256": fingerprint, "command": command}
    if reuse and target.is_file() and receipt.is_file():
        old = json.loads(receipt.read_text())
        if all(old.get(k) == v for k, v in identity.items()) and old.get("image_sha256") == hashlib.sha256(target.read_bytes()).hexdigest():
            return target
    result = subprocess.run(command, capture_output=True,
        env=os.environ.copy(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    log = result.stdout + result.stderr
    output_path(WORK, spec.artifact_id, "log").write_bytes(log)
    if (result.returncode or b"WARNING:" in log or b"ERROR:" in log or
            b"(manifold)" not in log or b"NoError" not in log or not target.is_file()):
        raise RuntimeError(f"Render failed: {spec.name}\n{log.decode(errors='replace')}")
    identity["image_sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
    receipt.write_text(json.dumps(identity, indent=2)+"\n")
    return target


def image(spec: BuildSpecification, alt: str) -> str:
    encoded = base64.b64encode(output_path(OUT, spec.artifact_id, "png").read_bytes()).decode()
    return f'<img loading="lazy" src="data:image/png;base64,{encoded}" alt="{escape(alt)}">'


def zoom_image(spec: BuildSpecification, alt: str) -> str:
    return f'<a class="zoom" href="#" aria-label="Enlarge {escape(alt)}">{image(spec, alt)}</a>'


def optimum_summary(estimates: dict) -> str:
    """Compare equal capacity in one explicit, representative rack configuration."""
    def row(bays, reinforcement, profile, layout="standalone"):
        return estimates.get(
            f"filament_rack_mw_vertical_round_{bays}_bay_middle_{layout}_{reinforcement}_{profile}")

    candidates = [(bays, micro, profile, row(bays, micro, profile))
                  for bays in (1, 2, 3) for micro in ("m1", "plain")
                  for profile in ("minimal", "fuller")]
    baseline = row(1, "plain", "fuller")
    balanced = row(1, "m1", "fuller")
    minimal = row(1, "m1", "minimal")
    starter = row(1, "m1", "minimal", "starter")
    extension = row(1, "m1", "minimal", "extension")
    if not all(item[3] for item in candidates) or not starter or not extension:
        return '<section id="quick-comparison"><h2>Quick comparison</h2><p>Waiting for the complete comparison estimates.</p></section>'

    def duration(seconds):
        minutes = round(seconds / 60)
        return f"{minutes // 60}h {minutes % 60:02d}m"

    def saving(value, reference):
        return round(100 * (1 - value / reference))

    def card(title, candidate, description, reference=False):
        bays, micro, profile, result = candidate
        grams, seconds = result["grams"] / bays, result["seconds"] / bays
        recipe = f'{bays} bay{"s" if bays > 1 else ""} · {"M1 / 1 wall" if micro == "m1" else "Plain / 2 walls"} · {"Minimal" if profile == "minimal" else "Fuller shells"}'
        comparison = ('Comparison reference' if reference else
                      f'{saving(grams, baseline["grams"])}% less filament · {saving(seconds, baseline["seconds"])}% less time')
        total = (f'Whole block: {result["grams"]:.0f} g · {duration(result["seconds"])}.'
                 if bays > 1 else 'One bay per block.')
        return f'''<article class="mini optimum"><h3>{title}</h3><p class="optimum-value">{grams:.0f} g <span>/ bay</span></p><p><strong>{duration(seconds)} / bay</strong></p><p class="optimum-saving">{comparison}</p><p>{recipe}</p><p class="small">{total} {description}</p></article>'''

    lightest = min(candidates, key=lambda item: item[3]["grams"] / item[0])
    fastest = min(candidates, key=lambda item: item[3]["seconds"] / item[0])
    winners = card('Least filament & fastest' if lightest == fastest else 'Least filament',
                   lightest, 'Shared internal dividers; both outer frames retained. No glue needed within this block.')
    if lightest != fastest:
        winners += card('Fastest', fastest, 'Lowest slicer time per bay in this comparison.')
    winners += card('Balanced starting point', (1, "m1", "fuller", balanced),
                    'Local reinforcement with fuller top skins; separate blocks remain easy to rearrange.')
    winners += card('More uniform shell coverage', (1, "plain", "fuller", baseline),
                    'Two nominal walls throughout, fuller top skins and both outer frames.', reference=True)
    glue_grams = starter["grams"] + 2 * extension["grams"]
    return f'''<section id="quick-comparison" aria-labelledby="comparison-title"><div class="eyebrow">At a glance · slicer estimates</div>
<h2 id="comparison-title">Think roughly {saving(balanced["grams"], baseline["grams"])}–{saving(lightest[3]["grams"] / lightest[0], baseline["grams"])}% less filament</h2>
<p>Example: <strong>rounded, vertical Middle pieces</strong>. Compare equal storage capacity, per bay. Reference: separate one-bay blocks, Plain / 2 walls / Fuller shells. The lightest and fastest choices below are among the 12 width-and-recipe combinations for this example, with both outer frames retained.</p>
<div class="optimum-grid">{winners}</div>
<p class="small"><strong>Which is strongest?</strong> Not established by these slices. Two walls provide more uniform shell coverage; M1 concentrates perimeters at junctions. Load tests are needed to rank strength.</p>
<details class="saving-details"><summary>Where the savings come from</summary><ul>
<li><strong>M1 / 1 wall:</strong> {saving(balanced["grams"], baseline["grams"])}% less filament than Plain / 2 walls, keeping Fuller shells and one bay.</li>
<li><strong>Minimal profile:</strong> another {saving(minimal["grams"], balanced["grams"])}% less filament and {saving(minimal["seconds"], balanced["seconds"])}% less time for that one-bay M1 block. It changes layer height as well as top skins.</li>
<li><strong>Fuse three bays:</strong> {saving(row(3, "m1", "minimal")["grams"], 3 * minimal["grams"])}% less filament than three separate one-bay M1 / Minimal blocks.</li>
<li><strong>Glue shared walls instead:</strong> one Starter + two Extensions uses {glue_grams:.0f} g, {saving(glue_grams, 3 * minimal["grams"])}% less than three separate one-bay M1 / Minimal blocks. This is an alternative to fusing those bays.</li>
</ul><p class="small">Savings are relative to the stated comparison, not additive. PETG, X1C, 5% gyroid and the same tested speed limits throughout. Time is the sum of separately sliced jobs, including their overhead; clips and glue are excluded. Other positions and orientations have their own estimates below.</p></details>
<a href="#catalog">Compare your configuration below ↓</a></section>'''


def copy_kit_downloads(directory):
    from estimate_filament_rack_prebuilds import sources, verified_prebuilds
    verified_prebuilds(directory, {'sources': sources()})
    exported = json.loads((directory / 'filament_rack_makerworld_manifest.json').read_text())
    downloads = set()
    for kit in KIT_SELECTION:
        archive_path = directory / (kit.artifact_id + '.zip')
        with zipfile.ZipFile(archive_path) as archive:
            metadata = json.loads(archive.read(kit.artifact_id + '.json'))
            if (archive.testzip() is not None or metadata['id'] != kit.artifact_id
                    or metadata['repository_source_sha256'] != exported['repository_source_sha256']
                    or [item['id'] for item in metadata['artifacts']] != list(kit.build_set.members)):
                raise ValueError('Kit archive differs from export: ' + kit.artifact_id)
            for item in metadata['artifacts']:
                if hashlib.sha256(archive.read(item['filename'])).hexdigest() != item['stl_sha256']:
                    raise ValueError('Kit STL bytes differ: ' + item['id'])
        shutil.copyfile(archive_path, OUT / archive_path.name)
        downloads.add(kit.artifact_id)
    return downloads


def write_guide(downloads=()) -> Path:
    from estimate_filament_rack_prebuilds import ESTIMATES, PROFILES, sources, estimate_items
    estimate_sources = sources()
    recorded = json.loads(ESTIMATES.read_text(encoding="utf-8"))
    if recorded.get('geometry_inputs', {}).get('sources') != estimate_sources:
        raise ValueError('Estimate geometry is stale; rerun the estimate batch before publishing')
    if recorded.get('profiles') != PROFILES:
        raise ValueError('Estimate recipes changed; rerun the estimate batch before publishing')
    items = estimate_items()
    expected_ids = {item.specification.name + '_' + profile for item in items for profile in PROFILES}
    expected_rows = len(expected_ids)
    for item in items:
        for profile in PROFILES:
            row = recorded['rows'].get(item.specification.name + '_' + profile, {})
            for key, value in item.metadata().items():
                if row.get(key) != value:
                    raise ValueError('Estimate configuration differs: ' + item.specification.name + ' / ' + key)
    if not recorded.get('complete') or set(recorded['rows']) != expected_ids or recorded.get('errors'):
        raise ValueError('Complete current catalog and label estimates are required before publishing')
    estimates = {ident: {**{key: row[key] for key in ('grams', 'seconds', 'warning')},
                         'tight_plate_fit': row.get('tight_plate_fit', False)}
                 for ident, row in recorded['rows'].items()}
    estimate_errors = {}

    def label_estimates(spec):
        params = dict(spec.parameters)
        rows = []
        for profile in ('minimal', 'fuller'):
            cells = []
            for reinforcement in ('m1', 'plain'):
                if params['label_position'] == 'none':
                    ident = Prebuild(params['orientation'], params['edge_style'], params['bay_count'],
                                     'middle', params['side_layout'], reinforcement).specification.name
                else:
                    ident = spec.name.replace('filament_rack_overview_', 'filament_rack_') + '_' + reinforcement
                result = estimates[ident + '_' + profile]
                minutes = round(result['seconds'] / 60)
                cells.append(f"<td><strong>{result['grams']:.1f} g</strong><span>{minutes // 60}h {minutes % 60:02d}m</span></td>")
            rows.append('<tr><th scope="row">' + ('Minimal' if profile == 'minimal' else 'Fuller shells')
                        + '</th>' + ''.join(cells) + '</tr>')
        return ('<table class="estimate-table"><caption>Entire ' + str(params['bay_count'])
                + '-bay Middle block · ' + params['edge_style'] + '</caption>'
                '<thead><tr><th>Profile</th><th>M1 · 1 wall</th><th>Plain · 2 walls</th></tr></thead>'
                '<tbody>' + ''.join(rows) + '</tbody></table>')
    titles = {"clips": "Separate clips", "shared_wall": "Glue · shared wall", "full_frames": "Glue · both walls"}
    benefits = {"clips": "Both end frames retained. Separate clips allow rearrangement.",
                "shared_wall": "Starter + Extension. One shared frame at the join saves material.",
                "full_frames": "Starter + Connecting. Integral lip alignment with both frames retained."}
    cards = []
    for kit, spec in zip(KIT_SELECTION, KIT_IMAGES, strict=True):
        filename = kit.artifact_id + ".zip"
        download = (f'<p><a class="download" href="{filename}" download>Download this kit (ZIP)</a></p>'
                    if kit.artifact_id in downloads else '')
        cards.append(f'''<article class="kit" data-orientation="{kit.orientation}" data-style="{kit.style}" data-bays="{kit.bays}" data-assembly="{kit.assembly}">
          <a class="zoom" href="#" aria-label="Enlarge {escape(filename)}">{image(spec, filename)}</a>
          <div class="cardtext"><span class="eyebrow">{kit.orientation} · {kit.style} · {kit.bays} bay{'s' if kit.bays > 1 else ''} per block</span>
          <h3>{titles[kit.assembly]}</h3><p>{benefits[kit.assembly]}</p>
          <p class="small">{5 if kit.assembly == 'clips' else 9} STL files · M1 · all four stacking positions</p>
          <div class="estimates" aria-live="polite"></div>
          {download}<details><summary>ZIP name and contents</summary><code>{filename}</code><p>Bottom, Middle, Top and Single in {'Standalone' if kit.assembly == 'clips' else 'both mating layouts'}, plus clip, assembly guide and parameter manifest. These downloads use M1. Plain and M2 are available through the customizable OpenSCAD source.</p></details></div></article>''')
    roles = {
        "bottom": ("Bottom", "No feet below; receiving slots above.", "Horizontal: right column."),
        "middle": ("Middle", "Feet below and receiving slots above.", "Horizontal: interior column."),
        "top": ("Top", "Feet below; closed upper face.", "Horizontal: left column."),
        "single": ("Single", "No stacking feet or receiving slots.", "One vertical level or one horizontal column."),
    }
    role_cards = ''.join(f'<article class="mini">{zoom_image(spec, roles[role][0])}<h3>{roles[role][0]}</h3><p>{roles[role][1]}</p><p class="small">{roles[role][2]}</p></article>' for role, spec in zip(ROLES, ROLE_IMAGES))
    edge_cards = ''.join(f'<article class="mini">{zoom_image(spec, title + " corner close-up")}<h3>{title}</h3><p>{text}</p></article>' for spec, title, text in zip(EDGE_IMAGES,
        ("Rounded", "Chamfered"), ("Curved outside transitions and matching rounded inside rims.",
        "Flat bevels on the treated edges and major shelf corners. Window curves remain rounded.")))
    micro_cards = ''.join(f'<article class="mini">{zoom_image(spec, title + " reinforcement cutaway")}<h3>{title}</h3><p>{text}</p></article>' for spec, title, text in zip(MICRO_IMAGES,
        ("Plain", "M1 · recommended", "M2 · more reinforcement"),
        ("No deliberate perimeter-inducing channels.", "Channels at junctions and connectors. Used in the full-size FR-004 print.",
         "Adds channels through broad faces, spines and diagonal arms. Adds more toolpaths and material.")))
    html = '''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Filament Rack — visual kit guide</title>
<style>
.estimate-table{width:100%;border-collapse:collapse;font-size:12px;margin:10px 0 18px}.estimate-table th,.estimate-table td{text-align:left;vertical-align:top;padding:8px 4px;border-bottom:1px solid #e1e8ea}.estimate-table thead{color:#286678}.estimate-table th:first-child{width:42%}.estimate-table td strong{white-space:nowrap;display:block}.estimate-table td span{white-space:nowrap;color:#5b6f78}.estimate-table tr.group-start th,.estimate-table tr.group-start td{border-top:2px solid #b5c7cd}.estimate-table .pending{color:#7a6c51;font-size:11px}.estimate-picker{max-width:350px;margin:16px 0}.recipe-table{border-collapse:collapse;width:100%;max-width:840px;margin:16px 0}.recipe-table th,.recipe-table td{text-align:left;border-bottom:1px solid #c3d5db;padding:10px}.estimate-table caption{text-align:left;font-weight:650;padding:8px 0}.recipe-scroll{overflow:auto}
:root{font-family:system-ui,-apple-system,Segoe UI,sans-serif;color:#243642;background:#f3f5f5;font-size:16px;line-height:1.5}*{box-sizing:border-box}body{margin:0}header{background:#173642;color:white;padding:52px max(5vw,24px)}header p{color:#c9dce2;max-width:780px;font-size:18px}h1{font-size:clamp(30px,4vw,50px);line-height:1.1;margin:12px 0 20px;letter-spacing:-1px}h2{font-size:28px;margin:0 0 8px}h3{font-size:19px;margin:6px 0}p{margin:8px 0 14px}.eyebrow{text-transform:uppercase;font-size:12px;letter-spacing:1.3px;font-weight:700}nav{display:flex;gap:22px;flex-wrap:wrap;margin-top:28px}nav a{color:#b5e0e6}main{max-width:1440px;margin:auto;padding:32px 5vw}section{margin:20px 0 60px}.intro{max-width:930px}.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:16px;margin:24px 0}.steps div{background:white;border-top:3px solid #438b9b;padding:18px}.steps strong{display:block;margin-bottom:6px}.steps p{font-size:14px;margin:0}.filters{display:flex;gap:16px;flex-wrap:wrap;padding:18px;background:white;border-radius:8px;margin:22px 0 12px}label{display:grid;gap:5px;font-weight:600;font-size:13px;flex:1;min-width:140px}select,button{font:inherit;padding:10px;border:1px solid #b5c7cd;border-radius:5px;background:white;color:#243642}button{cursor:pointer;align-self:end}button:hover{background:#edf6f7}.gallery{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px}.kit,.mini{background:white;border:1px solid #dce5e7;border-radius:10px;overflow:hidden}.kit img{width:100%;display:block;aspect-ratio:1200/920;object-fit:contain}.cardtext{padding:16px 20px 20px}.kit[hidden]{display:none}.small{font-size:13px;color:#5b6f78}.legend{display:flex;gap:22px;flex-wrap:wrap;margin:16px 0}.dot{display:inline-block;width:12px;height:12px;border-radius:50%;margin-right:8px}.row{display:grid;gap:20px}.four{grid-template-columns:repeat(4,minmax(0,1fr))}.three{grid-template-columns:repeat(3,minmax(0,1fr))}.two{grid-template-columns:repeat(2,minmax(0,1fr))}.mini{padding:18px}.mini img{width:100%;display:block;aspect-ratio:1200/920;object-fit:contain}.note{padding:16px 20px;background:#e4eef0;border-left:4px solid #438b9b;border-radius:4px;margin:20px 0}.warning{background:#fff1dc;border-color:#d4943e}code{display:block;overflow-wrap:anywhere;font-size:12px;margin:12px 0}summary{cursor:pointer;font-size:13px;color:#286678}dialog{border:0;border-radius:12px;padding:20px;max-width:min(96vw,1250px);max-height:96vh}dialog::backdrop{background:#152731cc}dialog img{display:block;max-width:100%;max-height:78vh;object-fit:contain}dialog button{float:right}footer{font-size:13px;color:#60717a;border-top:1px solid #cad8dc;padding:24px 0}a{color:#286678}.zoom{display:block}#count{margin:12px 0;color:#526c76}@media(max-width:1000px){.gallery,.four{grid-template-columns:repeat(2,minmax(0,1fr))}.steps{grid-template-columns:repeat(2,1fr)}}@media(max-width:620px){main{padding:20px}.gallery,.four,.three,.two,.steps{grid-template-columns:1fr}header{padding:32px 22px}}@media print{header{background:white;color:#173642;padding:20px}header p{color:#243642}nav,.filters,button{display:none}main{padding:0}.kit,.mini{break-inside:avoid}.gallery{grid-template-columns:repeat(2,1fr)}}
#caption{overflow-wrap:anywhere}
.optimum-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:18px;margin:24px 0 16px}.optimum{border-top:4px solid #438b9b}.optimum-value{font-size:36px;font-weight:750;letter-spacing:-1px;margin:16px 0 0;line-height:1.15}.optimum-value span{font-size:15px;font-weight:400;letter-spacing:0}.optimum-saving{font-size:14px;font-weight:650;color:#286678;background:#edf6f7;padding:8px;border-radius:4px}.saving-details{margin:16px 0}.saving-details summary{font-size:15px}.saving-details li{margin:8px 0}
</style></head><body>
<header><div class="eyebrow">Filament Rack / visual configuration guide</div><h1>Choose the kit.<br>Print the pieces you need.</h1><p>36 complete M1 kits. Pick the storage direction, bays per block, edge treatment and connection method. Every kit includes all four stacking positions.</p><nav><a href="#catalog">Kit gallery</a><a href="#positions">Parts inside every kit</a><a href="#edges">Edge close-ups</a><a href="#reinforcement">Reinforcement cutaways</a></nav></header>
<main><section class="intro"><h2>Four choices define your download</h2><div class="steps"><div><strong>1 · Direction</strong><p>Vertical: boxes upright; bays run across. Horizontal: boxes lying flat; bays run upwards.</p></div><div><strong>2 · Bays per block</strong><p>One, two or three bays fused into one print. Internal dividers are shared.</p></div><div><strong>3 · Edge treatment</strong><p>Rounded or chamfered. Matching treatment on the inside rims.</p></div><div><strong>4 · Connections</strong><p>Separate clips, glued shared walls, or glued joints with both walls retained.</p></div></div><p>The number of bays per block is not the total capacity. Print repeated blocks and the appropriate Bottom, Middle, Top or Single positions to make your arrangement.</p></section>
<section id="catalog"><h2>The 36 kit combinations</h2><p>These are exploded pairs of actual <strong>Single</strong> bodies. Their 14 mm display gap makes the mating parts visible; close the gap when assembling.</p><div class="legend"><span><i class="dot" style="background:#438b9b"></i>First block / Starter</span><span><i class="dot" style="background:#e4a15d"></i>Next block / Extension or Connecting</span><span><i class="dot" style="background:#243e57"></i>Separate clip, where applicable</span></div>
<div class="filters"><label>Direction<select id="orientation"><option value="">Both</option><option value="vertical" selected>Vertical</option><option value="horizontal">Horizontal</option></select></label><label>Edges<select id="style"><option value="">Both</option><option value="round" selected>Rounded</option><option value="chamfer">Chamfered</option></select></label><label>Bays per block<select id="bays"><option value="">All widths</option><option value="1" selected>1 bay</option><option value="2">2 bays</option><option value="3">3 bays</option></select></label><label>Connections<select id="assembly"><option value="">All three methods</option><option value="clips">Separate clips</option><option value="shared_wall">Glue · shared wall</option><option value="full_frames">Glue · both walls</option></select></label><button id="showall">Show all 36</button></div><p id="count" aria-live="polite"></p><div class="gallery">__CARDS__</div>
<div class="note">Shared-wall kits include both Starter and Extension; full-frame glue kits include Starter and Connecting. Each of those layouts is supplied in all four stacking positions. Clip kits contain the four Standalone positions. The common clip is included throughout, but fits only Standalone blocks.</div><p class="small">ZIP names identify the intended downloads; this overview does not imply those production archives have already been generated.</p></section>
<section id="positions"><h2>Inside every kit: four positions</h2><p>These renders show vertical use. Position controls the stacking feet and slots. Side layout independently controls lips, pockets and shared frames.</p><div class="row four">__ROLES__</div><div class="note"><strong>One level?</strong> Use Single. <strong>Two or more?</strong> Use Bottom and Top; repeat Middle for additional levels. Horizontal storage uses the same positions as right, interior and left columns. Use zero stack lean for horizontal storage; vertical kits use five degrees.</div><p>Repeat the same bay grouping and side layouts across mating levels or columns so the stacking tracks align. “Single” means no stacking connectors; “Standalone” means both end frames with separate-clip pockets.</p></section>
<section id="edges"><h2>Same corner, two edge treatments</h2><p>Close crops from the actual shelf/front corner. The broad flat crop faces are illustration cuts, not printed features.</p><div class="row two">__EDGES__</div></section>
<section id="reinforcement"><h2>The reinforcement is inside</h2><p>These cutaways expose one side frame. <strong>Orange marks removed channel volume</strong> that makes the slicer add local perimeters; it is not extra solid material.</p><div class="row three">__MICRO__</div><div class="note">The 36 kits above use M1. Plain and M2 have the same external options, so the extra recipes do not need another set of exterior renders. M1/M2 also reinforce the side joints where present; Plain disables those channels too. Slicer walls, infill and material are separate choices.</div><div class="note warning">The 6 mm / 0.1 mm-per-face lip coupon was not a press fit: use it for alignment and gluing. Glued assembly strength and horizontal load capacity have not been measured.</div></section>
<footer>Rendered directly from the parametric OpenSCAD geometry with Manifold. Colours distinguish parts and cutaway voids; they are not filament assignments. Adapted from <a href="https://makerworld.com/en/models/2503010-perfect-filament-storage#profileId-2751698">Perfect Filament Storage by GraysonTidbury</a> under <a href="https://creativecommons.org/licenses/by-nc/4.0/">CC BY-NC 4.0</a>.</footer></main>
<dialog id="lightbox"><button id="close">Close</button><img id="large" alt=""><p id="caption"></p></dialog>
<script>
let estimates=__ESTIMATES__, estimateErrors=__ESTIMATE_ERRORS__;
const estimateSources=__ESTIMATE_SOURCES__;
const layoutSets={clips:['standalone'],shared_wall:['starter','extension'],full_frames:['starter','linked']};
const layoutNames={standalone:'Standalone',starter:'Starter',extension:'Extension',linked:'Connecting'};
function estimateCell(id){const row=estimates[id];if(!row){const failed=estimateErrors[id]||estimateErrors[id.replace(/_(minimal|fuller)$/,'')];return `<td class="pending">${failed?'Validation failed — see data':'Not calculated'}</td>`;}const minutes=Math.round(row.seconds/60);return `<td><strong>${row.grams.toFixed(1)} g${row.tight_plate_fit?' †':''}</strong><span>${Math.floor(minutes/60)}h ${String(minutes%60).padStart(2,'0')}m</span>${row.tight_plate_fit?'<br><small>Extreme plate fit</small>':''}${row.warning?'<br><small>Slicer warning — see data</small>':''}</td>`;}
function updateEstimates(){const role=document.getElementById('estimate-role').value;for(const card of document.querySelectorAll('.kit')){const d=card.dataset;const layouts=layoutSets[d.assembly];let table=`<table class="estimate-table"><caption>${role[0].toUpperCase()+role.slice(1)} · one part per column</caption><thead><tr><th scope="col">Print recipe</th>${layouts.map(l=>`<th scope="col">${layoutNames[l]}</th>`).join('')}</tr></thead><tbody>`;for(const profile of ['minimal','fuller'])for(const reinforcement of ['m1','plain']){const title=profile==='minimal'?'Minimal':'Fuller shells';table+=`<tr class="${reinforcement==='m1'?'group-start':''}"><th scope="row">${title}<br>${reinforcement==='m1'?'M1 · 1 wall':'Plain · 2 walls'}</th>${layouts.map(layout=>estimateCell(`filament_rack_mw_${d.orientation}_${d.style}_${d.bays}_bay_${role}_${layout}_${reinforcement}_${profile}`)).join('')}</tr>`;}card.querySelector('.estimates').innerHTML=table+'</tbody></table>';}}
const selectors=['orientation','style','bays','assembly']; const cards=[...document.querySelectorAll('.kit')];
function update(){let count=0;for(const card of cards){const matches=selectors.every(key=>{const value=document.getElementById(key).value;return !value||card.dataset[key]===value});card.hidden=!matches;if(matches)count++}document.getElementById('count').textContent=`${count} of 36 kits shown · click a render to enlarge`;}
for(const key of selectors)document.getElementById(key).addEventListener('change',update);
document.getElementById('showall').addEventListener('click',()=>{for(const key of selectors)document.getElementById(key).value='';update()});
const dialog=document.getElementById('lightbox');for(const anchor of document.querySelectorAll('.zoom'))anchor.addEventListener('click',event=>{event.preventDefault();const source=anchor.querySelector('img');const target=document.getElementById('large');target.src=source.src;target.alt=source.alt;document.getElementById('caption').textContent=source.alt;dialog.showModal()});document.getElementById('close').addEventListener('click',()=>dialog.close());update();
</script></body></html>'''
    estimate_controls = '''<div class="note"><strong>Four print recipes, per individual part.</strong> Compare M1 reinforcement with one nominal wall against Plain with two. Each is sliced with Minimal and Fuller shells. Figures exclude separate clips and other blocks in the render.
<details><summary>Exact PETG profiles and estimate assumptions</summary><div class="recipe-scroll"><table class="recipe-table"><tr><th>Profile</th><th>Layer height</th><th>Top layers</th><th>Bottom layers</th></tr><tr><th>Minimal</th><td>0.25 mm</td><td>2; Bottom/Single: 3<br>No thickness minimum</td><td>3; no thickness minimum</td></tr><tr><th>Fuller shells</th><td>0.2 mm</td><td>5; minimum 1 mm</td><td>3; no thickness minimum</td></tr></table></div>
<p>Minimal reproduces the original author's economical structural settings, adapted to our PETG model. Single uses Bottom's three-top-layer rule. Fuller shells uses 0.2 mm layers and five top layers with a 1 mm minimum thickness. These recipes compare material and time consistently across the current model configurations.</p><p>All rows: Bambu X1C, 0.4 mm nozzle, Bambu PETG Basic, Engineering Plate, 5% gyroid, 40/60/80 mm/s outer/inner/infill limits, 245°C first layer then 255°C, 70°C bed. Supports and prime tower off; inherited auto brim retained. Arachne may add local wall paths. Each part is sliced alone in its back-down print pose. Time includes slicer job overhead; actual consumption and duration may differ. These estimates do not measure strength.</p><p><a href="filament_rack_prebuild_estimates.json">Detailed estimates and provenance (JSON)</a></p></details></div>
<p class="small">† Extreme plate fit: some vertical three-bay chamfered base pieces leave only about 0.005 mm across the strip beside the X1C exclusion zone. Their estimate requires a precisely recorded rotated placement. Slicer acceptance does not establish practical fit or adhesion; consider two bays for those pieces.</p>
<p id="estimate-progress" class="small"></p><label class="estimate-picker">Position to estimate<select id="estimate-role"><option value="bottom">Bottom / horizontal right</option><option value="middle" selected>Middle / horizontal interior</option><option value="top">Top / horizontal left</option><option value="single">Single / only column</option></select></label>'''
    label_cards = []
    for (orientation, position), spec in zip(LABEL_STATES, LABEL_IMAGES, strict=True):
        location = {"none": "Off", "bottom": "Bottom", "top": "Top"}[position]
        if orientation == "horizontal":
            location = {"none": "Off", "bottom": "Right", "top": "Left"}[position]
        detail = "Unobstructed opening; no added lip." if position == "none" else "One centered 50 × 12 mm recess per bay."
        label_cards.append(f'<article class="mini label-option" data-label-orientation="{orientation}">'
            f'{zoom_image(spec, orientation + " labels: " + location)}<h3>{location}</h3>'
            f'<p>{detail}</p><p class="small">Label position = {position}</p>{label_estimates(spec)}</article>')
    detail_cards = ''.join(f'<article class="mini">{zoom_image(spec, title)}<h3>{title}</h3><p>{description}</p>{label_estimates(spec)}</article>'
        for spec, title, description in zip(LABEL_DETAILS,
            ("Centered recess", "Sloped backing", "Choose your label size"),
            ("50 × 12 mm label, 0.6 mm recessed into a 3 mm-thick face. The 20 mm face leaves a border; its free edge follows the rack’s round or chamfer setting.",
             "This section exposes the 45° backing that builds the lip gradually in the existing print orientation. Flat section faces are illustration cuts.",
             "Example: 60 × 18 mm recess in a 26 mm-high face. Width, height, face height, recess depth and face thickness are configurable."), strict=True))
    labels = ('<section id="labels"><div class="eyebrow">Optional model feature</div><h2>A label for every bay</h2>'
        '<p>Choose the lower or upper front face. For horizontal storage, the same choices become right or left, '
        'respectively, in the orientation shown here. Fused blocks get one label recess per bay.</p>'
        '<label class="estimate-picker">Label view<select id="label-direction"><option value="vertical">Vertical</option>'
        '<option value="horizontal">Horizontal</option></select></label><div class="row three">'
        + ''.join(label_cards) + '</div><div class="row three label-details">' + detail_cards + '</div>'
        '<div class="note"><strong>In OpenSCAD: Labels → Off / Bottom / Top.</strong> This selects the label location, '
        'independently of the rack’s Bottom / Middle / Top / Single position. Face height is measured inward from '
        'the end of the existing shelf corner finish, excluding both edge transitions. The recess is centered in that flat area; the shelf round or chamfer remains visible beneath it. The pocket is for an adhesive label, with no retaining rails.</div>'
        '<p>The lip occupies part of the opening and needs a physical box-insertion check. Labels are off by default. '
        '<strong>The 36 download kits and their estimate tables are label-free;</strong> these illustrations explain '
        'an option for custom exports. The tables here are fresh slices of complete blocks using the exact illustrated label dimensions; cropped and sectioned views are illustrations. Custom label sizes require a new slice. Labeled-kit downloads are not included.</p></section>')
    html = html.replace('<section id="edges">', labels + '<section id="edges">', 1)
    html = html.replace('<a href="#edges">', '<a href="#labels">Labels</a><a href="#edges">', 1)
    html = html.replace('</style>', '.label-option[hidden]{display:none}.label-details{margin-top:24px}</style>', 1)
    label_script = """
function updateLabels(){const direction=document.getElementById('label-direction').value;for(const card of document.querySelectorAll('.label-option'))card.hidden=card.dataset.labelOrientation!==direction;}
document.getElementById('label-direction').addEventListener('change',updateLabels);updateLabels();
"""
    html = html.replace('</script>', label_script + '</script>', 1)
    html = html.replace('<div class="filters">', estimate_controls + '<div class="filters">', 1)
    html = html.replace('<main>', '<main>' + optimum_summary(estimates), 1)
    html = html.replace('<nav>', '<nav><a href="#quick-comparison">Quick comparison</a>', 1)
    html = html.replace('const selectors=', "document.getElementById('estimate-role').addEventListener('change',updateEstimates);updateEstimates();\nconst selectors=", 1)
    html = html.replace('__ESTIMATES__', json.dumps(estimates))
    html = html.replace('__ESTIMATE_ERRORS__', json.dumps(estimate_errors)).replace('__ESTIMATE_SOURCES__', json.dumps(estimate_sources))
    progress_script = "document.getElementById('estimate-progress').textContent='__EXPECTED_ROWS__ verified part/profile estimates · current production geometry.';"
    html = html.replace('</script>', progress_script.replace('__EXPECTED_ROWS__', str(expected_rows)) + '</script>')
    if downloads:
        html = html.replace('ZIP names identify the intended downloads; this overview does not imply those production archives have already been generated.',
                            'All 36 kit ZIPs are included. Their meshes and the displayed estimates use the current production geometry.')
    html = html.replace('</style>', '.download{display:inline-block;background:#286678;color:white;padding:10px 15px;border-radius:7px;text-decoration:none;font-weight:650}</style>', 1)
    html = html.replace('__CARDS__', ''.join(cards)).replace('__ROLES__', role_cards).replace('__EDGES__', edge_cards).replace('__MICRO__', micro_cards)
    target = output_path(OUT, "filament_rack_visual_overview", "html")
    target.write_text(html, encoding="utf-8")
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reuse", action="store_true", help="Reuse unchanged verified renders")
    parser.add_argument("--kit-directory", type=Path, help="Include verified current kit ZIP downloads")
    parser.add_argument("--only", nargs="+", help="Render selected image IDs; skip guide generation")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    WORK.mkdir(parents=True, exist_ok=True)
    executable, version = resolve_openscad()
    validate_build_declaration(DECLARATION, inventory_catalog(executable, SCENE), OUT)
    specs = SPECIFICATIONS
    if args.only:
        unknown = set(args.only) - {spec.name for spec in specs}
        if unknown:
            parser.error(f"Unknown image IDs: {sorted(unknown)}")
        specs = tuple(spec for spec in specs if spec.name in args.only)
    fingerprint = geometry_fingerprint()
    print(version, flush=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(render, spec, executable, fingerprint, args.reuse) for spec in specs]
        for index, future in enumerate(as_completed(futures), 1):
            print(f"{index}/{len(specs)} {future.result().name}", flush=True)
    if not args.only:
        downloads = copy_kit_downloads(args.kit_directory) if args.kit_directory else ()
        print(write_guide(downloads), flush=True)


if __name__ == "__main__":
    main()
