# Filament Rack

<!-- pages-link:start -->
## [Choose parts and download print files](https://roel-v.github.io/FilamentRack/)
<!-- pages-link:end -->

> [!TIP]
> **Like this design? [Boost GraysonTidbury on MakerWorld](https://makerworld.com/en/models/2503010-perfect-filament-storage#profileId-2751698)**
> Grayson designed the original rack and did most of the work!

Stackable storage for filament spools and boxes. Print one, two or three bays in a single piece, with rounded or
chamfered edges.

Choose how many blocks go across and how many rows to stack. The planner shows the assembled size,
spool capacity, exact STL files and number of copies to print. Download individual parts or the whole kit.

For example, choose upright spools, two bays per block, two blocks across and three rows high.
With removable clips, that holds 12 spools. Print two Bottom, two Middle, two Top and three clips.

- Use separate clips to keep blocks removable.
- Use shared-wall parts to save filament; glue their joining lips.
- Choose flat storage for spools lying on their sides. Those STLs already have zero lean.
- Labels are optional, with one recess per bay.

For custom sizes, open [filament_rack.scad](models/filament_rack.scad) in OpenSCAD. The source download includes the
required libraries.

The [SCADMaxx version](models/filament_rack.scadmaxx) has a dynamic Customizer that hides settings that don't apply to
your choices. [SCADMaxx](https://github.com/roel-v/SCADMaxx) also provides saved camera views, cross sections and
background rendering that keeps the editor responsive. Both versions use the same geometry.

[Build and release instructions](docs/workflows/filament-rack-release.md)

## Licensing

The parametric design, illustrations and STLs adapt [Perfect Filament Storage by GraysonTidbury](https://makerworld.com/en/models/2503010-perfect-filament-storage#profileId-2751698)
under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). Use them for noncommercial purposes and credit the original and adaptation.
The Python tooling and website code use the [MIT license](LICENSE). BOSL2 retains its BSD 2-Clause license.
Release builds generate comparison profiles and templates locally from an installed copy of Bambu Studio.

[Attribution and license notes](release/ATTRIBUTION.md).
