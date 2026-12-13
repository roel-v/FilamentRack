// Configuration decision charts: ../docs/workflows/filament-rack-configuration.md
/* [Output] */
$content_selected="filament_rack_body"; // [filament_rack_body:"(Print) Rack",filament_rack_inside_round:"(Print) Rack - matched window rounds",filament_rack_side_round_test:"(Test) Braced full-height side - matched window rounds",filament_rack_joint_lip_test:"(Test) Shared-wall joint - integral lip",filament_rack_joint_socket_test:"(Test) Shared-wall joint - receiving pocket",filament_rack_joint_pair_test:"(Test) Shared-wall joint - print pair",filament_rack_joint_fit_view:"(View) Shared-wall joint - fitted pair",filament_rack_shared_row:"(View) Shared-wall row - starter and extension",filament_rack_clip:"(Print) Side snap clip",filament_rack_assembly:"(View) Original rack assembly"]
// Selects the rack type for both Rack outputs and the Shared-wall row view.
variant="middle"; // [top,middle,bottom,single:"Single - no stacking connectors"]
// Number of bays fused into one printable block, with single shared frames.
bay_count=1; // [1,2,3]
// Top and single variants: decorative seams between fused bays, following Edge style and Edge size.
virtual_top_grooves=false;

/* [Preview] */
// F5: coarser curves; complete racks omit enclosed reinforcement channels. F6/STL keeps full detail.
fast_preview=true;

/* [Side connections] */
// Connected top/single variants use a stepped roof joint aligned with the divider centre.
side_layout="standalone"; // [standalone:"Standalone - both end walls",starter:"Starter - both end walls, recesses",linked:"Connecting - both end walls, lips and recesses",extension:"Extension - open left end, lips and recesses"]
side_clearance=.2; // [0:0.05:0.4]
// Lip reach into the matching recess; use the same value on both blocks.
side_projection=4; // [4:0.5:6]
side_reinforcement=true;

/* [Body dimensions] */
rack_width=84.2;
rack_height=220;
rack_depth=219;
side_thickness=6.5;
shelf_thickness=5;
back_thickness=10;
side_rail=15;
back_rail=20;
spine_width=24;
arm_width=24;
arm_angle=38;

/* [Stacking] */
// Matching 45-degree tapers at both ends; the bed-facing taper builds outward.
stack_foot_lead_in=true;
// 5 degrees for the original vertical stack; 0 for flush horizontal columns. Use the same value on mating blocks.
stack_lean=5; // [0:Horizontal - no offset,5:Vertical - original lean]
level_bottom=true;

/* [Second pass - edge finishing] */
// False gives the complete functional model with sharp contours and edges.
finish_edges=true;
// Outside rims plus the large shelf/front and shelf/back profile corners.
edge_style="round"; // [round,chamfer]
edge_size=2;
// Bay-facing window rims and exposed front edges of all retained frames. Keep Inside round at 0.
inside_bevel=0;
// Same inside edges, rounded. Set to edge_size to match outside; keep Inside bevel at 0.
inside_round=0;

/* [Labels] */
// One label per bay. Bottom/top become the two side positions when used horizontally.
label_position="none"; // [none:"Off",bottom:"Bottom",top:"Top"]
// Height of the flat front face, starting where the shelf corner finish ends; excludes edge transitions.
label_face_height=20;
// Exact rectangular label recess dimensions; centered in each front face.
label_width=50;
label_height=12;
label_recess_depth=.6;
// Front-to-back face thickness, including the recess; rear support slopes at 45 degrees.
label_face_thickness=3;

/* [Material study] */
// Fillets at the four Z-running inside side-to-shelf junctions.
junction_radius=0;
// Experimental enclosed channels that induce local perimeters.
micro_features="none"; // [none:"Plain",junctions:"M1 - junctions and connectors",faces:"M2 - M1 plus broad faces"]

/* [Side coupon] */
// Each original shelf panel extends this far inward from the tested side.
coupon_return_width=30;
// Thin remnant of the back panel on the print bed (six layers at 0.2 mm).
coupon_bed_thickness=1.2;

/* [Shared-wall joint coupon] */
joint_clearance=.2; // [0:0.05:0.4]
joint_projection=4; // [4:0.5:6]
joint_reinforcement=true;

/* [Hidden] */
include <lib/filament-rack/scene.scad>
