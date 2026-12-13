# Filament Rack Customizers

`models/filament_rack.scad` is the ordinary OpenSCAD entry point.
`models/filament_rack.scadmaxx` uses SCADMaxx native Customizer annotations with reactive `hidden` expressions.
Both include `models/lib/filament-rack/scene.scad`; geometry, catalog IDs, parameter names and defaults are shared.
The companion changes the interface, not the part. Hidden values are retained, not reset or substituted.

Visibility is declared in the companion's annotations. Small predicates in `customizer.scad` identify output families
and their effective rack roles. The rules follow parameters actually consumed by the shared scene:

- Rack controls are absent for the fixed coupons and separate clip. The clip keeps Spine width because it sets reach.
- Only the selected coupon's controls are shown. A lip-only coupon has no receiving-pocket clearance control.
- Variant and bay count are absent from the fixed original assembly. The shared-wall row keeps both, but hides Side
  layout because its Starter/Extension layouts are fixed by the scene.
- Joint clearance, projection and reinforcement appear for connected layouts and the shared-wall row.
- Virtual grooves appear for finished Top/Single roofs with multiple bays and positive edge size.
- Foot lead-ins appear only on roles with feet; base leveling appears only on base roles with nonzero stack lean.
- Edge controls disappear when finishing is off. Edge size remains for a connected roof because it also sets lip
  clearance. The matched-round output hides the styles it fixes internally. Inside round and chamfer are alternatives.
- Label dimensions appear only when a label position is selected. Material-study controls apply only to body outputs.

Customizer group-header visibility depends on the SCADMaxx build. The annotations hide controls; they do not promise
that every empty group header disappears. Body/connection dimensional assertions remain in the geometry.

## Validation

The native entry was checked with SCADMaxx
`2026.10.25-experimental-scadmaxx-all-features-2026-10-25_00-39`; standard compatibility used OpenSCAD `2026.09.27`.
Native annotations need a SCADMaxx build that supports the `@{hidden: expression}` syntax. No OEP8 feature flag was
needed by the tested build.

Run `tests/test_filament_rack_customizer.py` with Python and the release environment. Set `SCADMAXX_EXE`, `OPENSCAD_EXE`
and `OPENSCADPATH` to the chosen console launchers and pinned library providers. Configure TEMP/TMP on D: before running
on this Windows machine. `RACK_BASELINE_SCAD` optionally names an untouched pre-refactor scene snapshot.

The tests compare real parameter exports (all 41 defaults and selector labels), evaluate 310 visibility assertions in
the native interpreter, and compare exact triangle coordinates for five representative exports: a complete body,
a two-bay chamfered/labelled/reinforced connected top, clip, paired joint coupon and full-height side coupon.
Meshes must be watertight, consistently wound and have positive volume. The standard scene's default triangle
coordinates also match the pre-refactor scene exactly. Tests use explicit Manifold exports with successful diagnostics.

These are command-line checks of the actual annotation expressions and geometry. GUI widget reactivity was not
exercised; the user requested no computer use. No slicer, printer or publishing operation is needed for this change.
