"""Build native rack variants, their sharp structural pass, clip and review views."""
from pathlib import Path
import argparse

from artifact_paths import output_directory
from build_scad import BuildDeclaration, BuildSet, BuildSpecification, build_declaration

PRINTABLES = tuple(BuildSpecification(name=f"filament_rack_{role}",
                                    output=f"filament_rack_{role}", artifact="stl")
                   for role in ("top", "middle", "bottom", "single", "inside_round", "side_round_test", "clip"))
SHARP = tuple(BuildSpecification(name=f"filament_rack_{role}_sharp",
                               output=f"filament_rack_{role}", artifact="stl",
                               parameters=(("finish_edges", False),))
              for role in ("top", "middle", "bottom", "single"))
REVIEWS = (
    BuildSpecification(name="filament_rack_middle_png", output="filament_rack_middle", artifact="png"),
    BuildSpecification(name="filament_rack_sharp_review", output="filament_rack_middle", artifact="png",
                       parameters=(("finish_edges", False),)),
    BuildSpecification(name="filament_rack_assembly_png", output="filament_rack_assembly", artifact="png"),
    BuildSpecification(name="filament_rack_clip_png", output="filament_rack_clip", artifact="png"),
)
SIDE_CONNECTIONS = tuple(
    BuildSpecification(name=f"filament_rack_{role}_{layout}",
                       output=f"filament_rack_{role}", artifact="stl",
                       parameters=(("side_layout", layout), ("inside_round", 2),
                                   ("junction_radius", 1.5), ("micro_features", "junctions")))
    for role in ("top", "middle", "bottom", "single")
    for layout in ("starter", "linked", "extension")
)
SIDE_REVIEWS = (
    BuildSpecification(name="filament_rack_shared_row", output="filament_rack_shared_row", artifact="png",
                       parameters=(("inside_round", 2), ("junction_radius", 1.5), ("micro_features", "junctions"))),
)
MULTIBAY = tuple(
    BuildSpecification(name=f"filament_rack_{role}_{layout}_{bays}_wide",
                       output=f"filament_rack_{role}", artifact="stl",
                       parameters=(("bay_count", bays), ("side_layout", layout),
                                   ("inside_round", 2), ("junction_radius", 1.5),
                                   ("micro_features", "junctions")))
    for bays in (2, 3)
    for role in ("top", "middle", "bottom", "single")
    for layout in ("starter", "extension")
)
MULTIBAY_REVIEWS = (
    BuildSpecification(name="filament_rack_shared_row_3_wide",output="filament_rack_shared_row",artifact="png",
                       parameters=(("bay_count",3),("inside_round",2),("junction_radius",1.5),
                                   ("micro_features","junctions"))),
)
JOINT_TESTS = (
    BuildSpecification(name="fr_005_side_joint_test",output="filament_rack_joint_pair_test",artifact="stl",
                       parameters=(("joint_clearance",.2),("joint_reinforcement",True))),
    BuildSpecification(name="fr_006_side_joint_test",output="filament_rack_joint_pair_test",artifact="stl",
                       parameters=(("joint_clearance",.1),("joint_projection",6),("joint_reinforcement",True))),
)
TOP_SEAMS = tuple(
    BuildSpecification(name=f"filament_rack_top_{layout}_{style}_3_wide_grooved",
                       output="filament_rack_top", artifact="stl",
                       parameters=(("bay_count",3),("side_layout",layout),
                                   ("edge_style",style),("virtual_top_grooves",True),
                                   ("inside_round",2 if style=="round" else 0),
                                   ("inside_bevel",2 if style=="chamfer" else 0),
                                   ("junction_radius",1.5),("micro_features","junctions")))
    for style in ("round","chamfer") for layout in ("starter","extension")
)
FILAMENT_RACK_DECLARATION = BuildDeclaration(
    scad_file=str(Path(__file__).resolve().parents[1] / "models/filament_rack.scad"), specifications=PRINTABLES + SHARP + REVIEWS + SIDE_CONNECTIONS + SIDE_REVIEWS + MULTIBAY + MULTIBAY_REVIEWS + JOINT_TESTS + TOP_SEAMS,
    build_sets=(BuildSet("printables", tuple(s.name for s in PRINTABLES)),
                BuildSet("sharp", tuple(s.name for s in SHARP)),
                BuildSet("review", tuple(s.name for s in REVIEWS)),
                BuildSet("side_connections", tuple(s.name for s in SIDE_CONNECTIONS)),
                BuildSet("side_review", tuple(s.name for s in SIDE_REVIEWS)),
                BuildSet("multibay", tuple(s.name for s in MULTIBAY)),
                BuildSet("multibay_review", tuple(s.name for s in MULTIBAY_REVIEWS)),
                BuildSet("joint_tests", tuple(s.name for s in JOINT_TESTS)),
                BuildSet("top_seams", tuple(s.name for s in TOP_SEAMS))),
)

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--openscad", type=Path)
    parser.add_argument("--output-directory", type=Path, default=output_directory("filament-rack"))
    args = parser.parse_args()
    build_declaration(FILAMENT_RACK_DECLARATION, openscad_exe=args.openscad,
                      output_directory=args.output_directory)
