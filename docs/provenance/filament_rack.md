# Perfect Filament Storage native reconstruction

## Source revision

`SRC-PERFECT-FILAMENT-STORAGE-STARTER`, recorded 2026-09-26:

- Local user-supplied source:
  `E:\Dropbox\3D Printing\3rd party designs\20260916 Perfect filament storage\Starter_Set.3mf`.
- SHA-256: `ffb512847c121b9727a9e4f3ca128417a0af3eec22cc52fac74f3b6b23a46a7f`.
- Embedded title: **Perfect Filament Storage**; designer: **GraysonTidbury**;
  license metadata: **BY-NC**; design ID: `USb9b2d4725b5607`.
- Embedded objects: Top Rack, Middle Stacking Rack, Bottom Storage, Snappy_Clip.
  Body triangle counts: 17,504 / 17,664 / 17,900; clip: 52.
- Native SCAD is a derivative reconstruction. Preserve the designer attribution
  and the source's noncommercial license condition when sharing it.
- The user's separately edited `filament_rack.3mf`, baseline coupon and printer
  job are not modified by this workflow. Historical coupon records remain in
  [filament_rack_test.md](filament_rack_test.md).

## Extraction and authored model

Run `python tools/run_design.py filament-rack tools/extract_filament_rack.py <Starter_Set.3mf>` with numpy and
trimesh available. The extractor requires the fingerprint above, reads the four
embedded numeric meshes, rotates them into the common rack frame, normalizes
each reference to its minimum XYZ, and writes STLs plus a manifest under
`.artifacts/reference/perfect-filament-storage` using the shared path helper.
Those meshes are comparison references only. No production SCAD imports them.

The native entry point is `models/filament_rack.scad`. Its library is
`models/lib/filament-rack`. Measurements, formulas and fit assumptions are in
[the canonical dimension ledger](../dimensions/filament_rack.md), routed from
the repository's external-asset index. Reusable geometry is uncolored.

The reconstruction keeps one sharp outer profile and one mirrored window
profile. The separate finishing functions apply the profile radii; a regular
BOSL2 offset sweep owns the outside-face edge network. A finite-width spool bay
leaves the side frames, back and shelves. Shelf lead-ins and optional inside
window bevels have their own local cutters. This integrated profile construction
avoids independently rounded solids meeting on almost-coincident exterior faces.

Defaults reproduce source-style finishing. `finish_edges=false` exposes the
complete sharp structural pass including the connectors. `variant` selects top,
middle or bottom. The original bottom's leveling wedge can be disabled with
`level_bottom=false`. The snap clip joins neighboring columns; the sliding feet
connect stacked levels.

On 2026-09-29 the user requested a 45-degree build ramp on the stacking feet
after observing rough unsupported starts, then requested the same taper at
the opposite end for symmetry. Top/middle feet now taper within their original
envelope over 4.115 mm at each axial end; the central 35.0531 mm keeps its full
dovetail profile. `stack_foot_lead_in=false` restores square ends. Socket
geometry and overall foot bounds are unchanged. See
[the design note](../../models/lib/filament-rack/notes/stacking_feet.md) and the
dimension ledger for scope and the reduction in bearing area. This later change
is not included in the original reconstruction comparison percentages below.

## Approximation and validation

The first native revision intentionally omits small socket-mouth trims and
simplifies shelf/side-frame corner blending. The bottom floor/back planes are
idealized to exact perpendicular five-degree planes (about 0.1 mm from source).
Curve tessellation is regenerated. These differences are localized; the mating
foot, track and snap dimensions are separately measured.

On 2026-09-26 the Manifold-exported default meshes differed from the aligned
reference by **0.408% top, 0.429% middle, 0.484% bottom and 0.032% clip**, measured
as `(volume(native−source)+volume(source−native))/volume(source)`. This is a solid
geometry comparison, not a sliced-filament estimate or a maximum surface error.

Every default part was one watertight, consistently wound component. Rack bodies
have Euler characteristic −6 (genus 4); the clip has Euler characteristic 2
(genus 0). Stacked native top/middle bodies have zero positive-volume collision
in their locked pose. The source's clip interference is retained; it requires
elastic deflection and remains physically untested in the native version.
The three sharp body exports were also single genus-4 manifold solids. A resized
100 × 240 × 230 mm body with a 30 mm spine, and the alternate chamfer/0.8 mm
inside-bevel combination, passed mesh checks. F5 and F6 views were compared,
including reverse views of the socket faces and window rims.

`tests/verify_filament_rack.py` checks these properties and optionally compares
the reference meshes. Build outputs and JSON reports live directly under
`.artifacts/output/filament-rack`. OpenSCAD development build
`D:\openscad\OpenSCAD-2026.08.23-x86-64\openscad.com` was used with explicit
`--backend Manifold --summary all`. Installed BOSL2 is loaded from
`C:\Users\Roel\Documents\OpenSCAD\libraries\BOSL2-master`.

## Coupon close-up and inside-edge investigation

Photo-observed source: `E:\Dropbox\Camera Uploads\2026-09-26 15.01.41.jpg`,
Dropbox ID `id:2TOewkaZEtUAAAAAAA3BMg`. The close-up shows a rough bead along the
spool-facing lip of the opening and regular layer ridges across the adjoining
underside. Its broad outside face is comparatively smooth. The image is not a
dimensional measurement.

Mesh sections confirm a real asymmetry: the broad outside face has a **2 mm
round**, while the opposite, spool-facing face is **sharp**. Separately, the
window's in-plane corner radii are **12 and 20 mm** at the diagonal transitions;
the outside arm transitions are **16 mm**. These are different edge treatments,
not one uniform fillet applied everywhere.

In the supplied back-down print pose the top of a window is a downward-facing
roof. Its circular transition passes through shallow overhang angles, unlike the
straight 38-degree arm. That geometry is a plausible contributor to the rough
underside; the photo alone cannot establish extrusion, cooling, seam placement
or the dominant cause. It is separate evidence from the full-size broad-face
waviness, which the shortened baseline coupon did not reproduce.

The native model exposes `inside_bevel` independently (source default 0;
experimental 0.8 mm) and `edge_style="chamfer"` for controlled comparisons.
Neither is claimed to cure the print defect, and a face-edge bevel does not
eliminate the window roof's in-plane overhang. No microfeatures, slicer settings,
3MF changes or new print job are included in this reconstruction.

## Matched inside rounds and full-height side test

On **2026-09-26**, the user requested the inside window rims to have the same
round as the outside rims, followed by a coupon retaining one entire side at
full print height. `inside_round=2` supplies that second-pass treatment. Its
flared circular window cutters mirror the outside R2 sweep; the in-plane
window outlines, roof curves, stacking interfaces and clip bearing lands remain
unchanged. The independent sharp construction and source-style default remain
available with `finish_edges=false` and `inside_round=0`, respectively.

The production catalog output `filament_rack_inside_round` applies matching
rounds to the selected `variant` (middle by default). Its current complete STL
is `.artifacts/output/filament-rack/filament_rack_inside_round.stl`.

The **print-test file** is
`.artifacts/output/filament-rack/filament_rack_side_round_test.stl`, exported from
`models/filament_rack.scad`. The reusable coupon module preserves the revised
middle rack's side at X=0..6.5, including both complete openings and the clip
recess. It retains 30 mm-wide strips of both original 5 mm shelf panels as
full-height braces, making the coupon **36.5 × 220 × 219 mm (X × Y × Z)**.
The back panel between these returns is reduced to a **1.2 mm bed-contact base**,
equivalent to six 0.2 mm layers. The returns omit stacking feet and sockets via
`include_stack_interfaces=false`; the complete rack keeps those interfaces.
Both support dimensions are exposed in the entry point's **Side coupon** section.

This revises the initial unbraced side coupon at the user's request for more
bed contact and support resembling the complete rack. The output identity stays
`filament_rack_side_round_test`, labeled **(Test) Braced full-height side - matched
window rounds**. Import it in its exported orientation:
**219 mm must remain the print height**, with the original back edge on the bed.
Laying the large side face on the bed would change the tested overhangs.

Use the same PETG profile, layer height, two-wall setting and other settings as
the baseline for this comparison. The STL contains geometry, not wall-count or
infill settings. No microfeatures are included in this edge-treatment test.
Keeping full height restores the roofs' distance above the bed. Retaining shelf
strips restores support along both ends of the side, but the cropped part still
changes stiffness, layer time and cooling. A successful print would
support this rim treatment; it would not by itself explain the earlier broad-face
waviness. These export checks do not establish a physical result or sliced
filament weight; the later user-reported Coupon 2 result is recorded below.

The Manifold exports were one watertight component each: genus 4 for the complete
rack, genus 2 for the coupon, with the expected bounds and no zero-area faces.
`tests/verify_filament_rack_rounding.py` confirms zero measurable difference
between the tested X=0..6.5 side and a Boolean crop of the complete revised STL. The outside
rim and X=4 clip bearing land are unchanged on both sides. Mirrored inner/outer
window sections agree within 0.002 mm; deviation from an ideal R2 circle is
below 0.013 mm at the checked sections, attributable to tessellation. The report
is `.artifacts/output/filament-rack/filament_rack_side_round_test_validation.json`.
The support check confirms continuous material in both shelf returns, a 1.2 mm
base between them, and removal of the rest of the thick back panel. Flat Z=0
mesh faces total **7003.5 mm2**, versus **913.5 mm2** for the unbraced side: about
**7.7 times the bed-contact area**. This is a geometric measurement, not a
guarantee of adhesion. The coupon's solid CAD volume is about 36.1% of the complete
rounded rack's; this is not a sliced filament estimate. Neither adhesion nor
stiffness was physically established by these export checks.

An F5 overview is checked against the Manifold render; inspect the underside
and both shelf/base junctions when changing the support dimensions. Window rims
and the clip recess were reviewed from both faces in the rounded-side revision
and are preserved geometrically in this braced coupon.

Re-export the print-test file with:

```powershell
.\tools\export_catalog.ps1 -InputFile .\models\filament_rack.scad `
    -Outputs filament_rack_side_round_test -Artifact stl
```

Replace `stl` with `png` to regenerate its review image. The coupon and the full
rounded variant are included in `build/build_filament_rack.py`. The full variant
can also be exported individually with output `filament_rack_inside_round`.

## Coupon 2: user-reported print result, 2026-09-27

The user assigned **Coupon 2** to the completed braced full-height coupon
discussed above. This identifies the physical print attempt; it does not rename
the stable `filament_rack_side_round_test` catalog output or its current files.
The original association with that geometry was based on the conversation.
Later on 2026-09-27, the SD-card job and cached Studio mesh were recovered and
retained. The mesh matches the current STL's triangle connectivity and vertices
within 0.000011 mm. The job agrees with Studio's completed-print display.
The original CAD export source snapshot remains unavailable. See
[`filament_rack_settings.md`](filament_rack_settings.md) for the evidence and hashes.

Printer/material context: Bambu X1C, Bambu PETG Basic. The intended recipe was
two walls, 5% gyroid and 0.2 mm layers with the existing filament profile. The
subsequently recovered G-code confirms these settings and PETG Basic.

Physical observations reported by the user, not independently photo-inspected:

- Broad-face waviness remains, but is substantially less pronounced than on
  the earlier full prints.
- Several filament jams interrupted printing when the part was already high.
  Their heights, durations and causes are unknown. Extra cooling during the
  pauses is a hypothesis, not an established explanation for the improvement.
- The inside window corners remain rough despite the matched rim rounding.
- A separate defect appears at the sharp inside junctions between the side
  and the panels the user calls the front and back, explicitly distinct from
  the window/support-rib edges. On some layers, filament appears stretched
  across the corner, as if it cut across the intended turn. The user also saw
  this, less prominently, on an earlier full print. Exact coordinate spans
  await visual confirmation.

The corner-spanning strands may be deposited perimeter lines pulling away
from the corner; travel stringing and commanded toolpath changes have not been
excluded. Ringing has not been established as the cause of the broad waviness.
The next comparison, **Coupon 3 / FR-003**, has been prepared with unchanged
geometry and reduced outer-wall, inner-wall and sparse-infill limits of
40/60/80 mm/s, retaining the other verified baseline settings. Its validation
receipt and separate transfer report record preparation/upload status; a
physical result has not been reported. Record corner fidelity, window-rim roughness and
broad-face waviness separately when evaluating it.

## Chamfer-style shelf corners, 2026-09-29

The user reported that `edge_style="chamfer"` still left rounded front/back
corners at both shelves. The YZ outline was indeed always processed with
circular radii independently of the style used by the X-face edge sweep.
`rack_finish_outline()` now receives the selected style and replaces its four
shelf/front and shelf/back arcs with straight bevels in chamfer mode. These
bevels preserve the arcs' bisector cut depths; their dimensions and derivation
are recorded in the dimension ledger. V-arm and window contour radii remain
unchanged, and round mode retains its original path.

Manifold exports for a single-bay top, three-bay middle starter and two-bay
bottom extension passed watertightness, winding, single material-component,
shell topology and minimum-face-area checks. These checks included 2 mm inside
bevels, 1.5 mm junction fillets and M1 reinforcement. The three-bay round-mode
regression export has exactly the same vertices and faces as the preceding
validated export. Native F5 preview and front/rear F6 renders were reviewed.
The ignored output receipt is `filament_rack_profile_chamfer_validation.json`
in `.artifacts/output/filament-rack`; validation meshes and reproduction scripts
are under `.artifacts/tmp/filament-rack-profile-chamfers`. No physical print
test or slicing estimate has been made for this correction.

## Virtual top seams in fused blocks, 2026-09-29

The user requested optional grooves across a multi-bay block's otherwise flat
top, resembling the joins between separately printed bays. The Customizer
option `virtual_top_grooves` defaults to false and is forwarded to complete
parts and the shared-row view. The user's subsequent correction restricts its
effect to `variant="top"`; middle/bottom ignore it, including its depth assertion.
With finishing enabled, it cuts N−1 shallow
Z-running valleys into the +Y shelf surface. Their X positions now match the
centres of shared frames and the stepped top joints described below,
including the extension origin correction. Depth and half-width follow
`edge_size`; section shape follows `edge_style`. The round section consists
of two meeting convex quarter-rounds, while the chamfer section has 45-degree
flanks. The existing outer profile trims both ends. Exact dimensions and
remaining shelf thickness are recorded in the dimensional ledger.

Six Manifold mesh checks covered three-bay round/chamfer blocks, two-bay
bottom extensions in both styles, a single-bay enabled case and a disabled
three-bay case. All were watertight with one material component, consistent
winding and no zero-area faces. Enabled single-bay and disabled multi-bay
geometry matched their preceding meshes exactly. A three-bay chamfer comparison
removed 846.186 mm³ at each of the two intended seams; residual difference
outside those envelopes was below 0.00004 mm³ (float32 mesh comparison noise).
Native F5 and F6 full views plus close views of both groove styles were reviewed.
The validation receipt is `.artifacts/output/filament-rack/filament_rack_virtual_seam_validation.json`;
reproduction scripts and meshes are in `.artifacts/tmp/filament-rack-virtual-seams`.
No physical test or slicing result is claimed.

After the top-only correction, the top round mesh was confirmed unchanged,
and enabled middle/bottom meshes exactly matched their previous ungrooved
counterparts. A top chamfer mesh was also checked and the current previews
now show top variants for both edge styles. The subsequent alignment redesign
is described below and in `models/lib/filament-rack/notes/shared_side_wall.md`.

## Centred, stepped top joint, 2026-09-29

The user approved implementing the stepped top joint for inspection of its
printability. Connected top variants now retain the full divider below a
recessed ledge while their top panels meet over the divider centre. Virtual
grooves move onto the same centres. A matching 45-degree rear root/recess
stays within the existing back-panel thickness, providing bedward support
for the projecting panel without entering the usable bay. Middle/bottom
variants and the frozen FR-005 test geometry keep the old joint.

The upper connector moves with the seam. Its thickness and Y position derive
from the roof thickness, edge size, joint clearance and a nominal 0.4 mm skin.
With the default 2 mm edge finish and 0.2 mm clearance the upper lip is 1.8 mm
thick. This keeps the cleared pocket below the decorative groove. The lower
3 mm connectors remain unchanged. The upper lip's stiffness/peel strength is
unverified; it needs a physical test, and the old coupon is not evidence of
fit for this new top joint. Both mating top parts must use the new design.

Construction uses one maximum-envelope sweep and two local end masks. A
through-cutter for each top end-frame window avoids zero-width membranes
where partial cutters would meet quantized hole faces. The explicit rear
taper and connector lead-ins vary along Z; the main roof step is otherwise
constant in the print direction. All selected dimensions and assumptions
are recorded in the dimension ledger.

Validation covered 11 published top meshes (the seven existing connected
top builds plus round/chamfer three-bay grooved starter/extension pairs) and
two local one-bay chamfer meshes. All passed Manifold, watertightness, winding,
one material component, shell topology and minimum-face-area checks. Six
assembled pair checks had less than 0.000001 mm³ solid overlap. The chamfer
pair also cleared insertion positions 1, 2, 4 and 8 mm apart. Interior bay
probes stayed clear, and a middle-rack regression had exactly identical
vertices/faces to its preceding export. F5/F6 assembly views, print pose,
underside, connector section and rear-root close-up were reviewed.

The repeatable build set is `top_seams` in `build/build_filament_rack.py`.
Current STLs, review PNGs and `filament_rack_stepped_roof_validation.json` are
under `.artifacts/output/filament-rack`; investigation scripts are under
`.artifacts/tmp/filament-rack-stepped-roof`. No slicer or physical-print
validation is claimed for the stepped joint.

## Faster F5 preview, 2026-09-29

`Fast preview` is enabled by default in the Filament Rack scene. During F5 it
uses coarser curve tessellation and four rather than twelve edge-sweep steps;
complete rack bodies omit their enclosed body/connector reinforcement cuts.
The visible profiles, feet, pockets, lips, rear roots and optional top grooves
remain present. Disable the toggle to inspect the detailed F5 geometry.
Both the scene quality settings and library simplifications require `$preview`,
so normal F6 renders and STL exports retain full detail and selected channels.

A sequential, fresh-process command-line benchmark of the rounded top shared
row (two three-bay blocks, R2 inside rims, 1.5 mm junctions, M1 channels and
virtual grooves, 1200×800 PNG) took 61.05 seconds before and 8.06 seconds with
Fast preview: 7.57× faster. The normalized CSG tree fell from 1510 to 724
elements. These are complete CLI preview timings on this machine, not a
guarantee of the same GUI refresh time. Both preview images were inspected.

A full Manifold STL export of the three-bay rounded top starter passed mesh
validation and matched the preceding full-detail export's vertices and faces
exactly, including its 34 enclosed cavity shells. Receipt:
`.artifacts/output/filament-rack/filament_rack_preview_validation.json`.
The isolated benchmark and verifier are under `.artifacts/tmp/filament-rack-preview`.

## Local edge-profile masks, 2026-09-29

Replaced the rack body's general `offset_sweep()` calls with a constant-section
prism, local roof-step cuts and rim masks. The roundover cross-section comes
from the installed BOSL2 `mask2d_roundover()` in
`C:/Users/Roel/Documents/OpenSCAD/libraries/BOSL2-master/masks.scad`.
The `edge_profile()` attachment wrapper only handles supported primitive parent
shapes, so `models/lib/filament-rack/edge_masks.scad` places that cross-section
on this rack's existing silhouette. Straight spans and sampled curved corners
share mask vertices. This small direct mesh construction avoids general polygon
offsets and repeated reconstruction of the entire rounded frame.

The profile extrusion and cutters retain the same full-precision vertices.
Using a 2D CSG region for the extrusion quantized its boundaries and created
thin residual faces against the mask; separate arc/line cutter solids also
introduced unnecessary junctions. Native constant-section polyhedra and joined
rim masks avoid those failures. A `render()` boundary around the finished
envelope prevents F5's Boolean normalization from distributing all roof
selectors across all rim masks. No functional sizes or mating clearances were
changed. This is a new tessellation of the requested finish, not an assertion
of identical triangles to the offset-sweep implementation.

Twenty representative Manifold exports passed watertightness, winding, material
component, shell topology, minimum-face-area and unchanged-bound checks. They
cover top/middle/bottom, starter/linked/extension, one/two/three bays, round and
chamfer finishes, sharp variants and the braced side coupon. Top three-bay
round/chamfer pairs also passed overlap checks at insertion gaps 0, 1 and 4 mm
and clear-bay probes. F5 and F6 assembly views, an underside view, a rear-root
close-up and a connector section were reviewed. The four `top_seams` STLs were
regenerated; no slicing, printer upload or physical validation was performed.

At unchanged full-detail settings, the same fresh-process 1200×800 six-bay
preview benchmark now takes **6.25 s versus 61.05 s** (9.77× faster).
Fast Preview takes **4.17 s versus 8.06 s** (1.93× faster). These are local CLI
measurements, not guaranteed GUI refresh times. The existing Fast Preview
toggle and F6 full-detail behavior remain available.

Receipt: `.artifacts/output/filament-rack/filament_rack_edge_masks_validation.json`.
Review images share the `filament_rack_edge_masks_` prefix in that output family.
The implementation investigation and checks are retained under
`.artifacts/tmp/filament-rack-edge-masks`; timings use the existing
`.artifacts/tmp/filament-rack-preview/benchmark.py`.

## Matching real roof seams to virtual grooves, 2026-09-29

The user's annotated connector-side roof corner exposed a visual mismatch:
the real seam followed the entire rounded outline as an end-frame rim, while
the virtual groove used a constant XY section along Z. At the large rear and
front corner radii this left a wider/deeper real-joint notch. Mesh validity and
fit checks alone did not detect that cosmetic discrepancy.

`rack.scad::roof_seam_cut` now owns both real and virtual roof grooves, using
the same `rack_top_seam_profile` and the existing silhouette to terminate them.
Lower end-frame rims, rear supporting taper, connector dimensions, clearance,
and bay dimensions retain their existing definitions. The change applies to
connected top variants with rounding or chamfers and does not affect middle
or bottom variants.

Validation covers the eleven connected-top build presets and a middle-rack
regression, with Manifold exports, bounds, watertightness, winding, shell counts
and minimum face area. Both three-bay styles were checked for mating overlap
at gaps 0/1/4 mm and clear bay volumes. Bidirectional differences between an
assembled real seam and an internal virtual seam were measured in rear, front
and roof crops; the largest residual is 0.00122 mm³, consistent with binary STL
coordinate quantization when aligning different bay positions (acceptance
0.005 mm³). Rear-corner differences are below 0.000002 mm³ for both styles.
Comparison scenes show the actual pair in two colors beside the single-piece
virtual seam. No new physical fit or printability claim is made.

Recipe and checks: `.artifacts/tmp/filament-rack-roof-transition`.
Receipt: `.artifacts/output/filament-rack/filament_rack_roof_transition_validation.json`.

The receiving part still exposes a flat 45° rear support seat when viewed
alone. A follow-up screenshot on 2026-09-29 showed this seat and prompted a
fresh isolated-versus-assembled render from the current source. The adjacent
roof covers the seat in the assembled joint; the seat is not the visible
outer roof roundover and must retain its mating geometry. The two cropped
renders are `filament_rack_roof_support_separate.png` and
`filament_rack_roof_support_joined.png` in the output family. This follow-up
changed no manufacturing geometry.

## FR-007 front-edge correction, 2026-10-04

The user reported the first real rack test print with two finishing issues.
The three-bay Middle/M2 chamfered rack in the OpenSCAD annotation matches the
FR-007 preparation record. Annotation `d5f9255d-f5cb-47cd-a3f5-299f13fabfeb`
(2026-10-04 11:52:38 UTC) says �Purple: chamfering edges doesn't work quite
right� and �Red: not chamfered�. Its saved image marks the side/shelf front
junctions in purple and the bay-facing outer-frame front edges in red.
This is user-reported physical evidence plus inspected CAD annotation;
no fit, strength, print settings or numerical physical measurements were supplied.

`rack.scad` now selects every retained bay-facing frame edge, including the
two outside frames. For chamfered edges with junction fillets, a local front-cap
mask follows the existing quarter-circle corner and transitions from the inside
bevel to the shelf lead-in. The straight mask stops at that arc's tangent.
This replaces the premature miter that left raised, unfinished fillet tips.
Dimensions and derivation are in the dimensional ledger. Stable output IDs
and the frozen FR-007 print job are preserved.

Validation: OpenSCAD 2026.09.27 Manifold, installed BOSL2 2.0.751;
three-bay Middle, 2 mm inside/outside chamfers, R1.5 junctions, M2 channels.
Manifold reports NoError and the original 239.6 x 224.115 x 219 mm envelope.
Mesh inspection confirms consistent winding, watertight shells, one positive
material shell and the expected 90 enclosed reinforcement cavity shells;
minimum triangle area is 0.00009978 mm2. The new geometry has not been printed.
Investigation sources and annotation are in the platform workspace under
`.artifacts/tmp/filament-rack-print-fixes`.
