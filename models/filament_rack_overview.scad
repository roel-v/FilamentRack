// Presentation-only scene for the kit guide. Uses the production geometry.
/* [Output] */
$content_selected="filament_rack_overview"; // [filament_rack_overview:"(View) Kit configuration overview"]
scene="kit"; // [kit,role,edge,reinforcement,label,label_detail,label_section]
orientation="vertical"; // [vertical,horizontal]
assembly="shared_wall"; // [clips,shared_wall,full_frames]
variant="single"; // [bottom,middle,top,single]
bay_count=1; // [1,2,3]
edge_style="round"; // [round,chamfer]
micro_features="junctions"; // [none,junctions,faces]

/* [Label illustration] */
label_position="none"; // [none,bottom,top]
label_face_height=20;
label_width=50;
label_height=12;
label_recess_depth=.6;
label_face_thickness=3;

/* [Hidden] */
include <BOSL2-master/std.scad>
include <common/components.scad>
use <lib/filament-rack/rack.scad>
use <lib/filament-rack/interfaces.scad>
use <lib/filament-rack/reinforcement.scad>
use <lib/filament-rack/side_connections.scad>
$fa=4; $fs=.4;
rack_width=84.2; rack_height=220; rack_depth=219;
side_thickness=6.5; shelf_thickness=5; back_thickness=10;
side_rail=15; back_rail=20; spine_width=24; arm_width=24; arm_angle=38;
stack_lean=5; level_bottom=true; finish_edges=true; edge_size=2;
inside_round=2; inside_bevel=0; junction_radius=1.5;
side_projection=6; side_clearance=.1; side_reinforcement=true;
stack_foot_lead_in=true; virtual_top_grooves=true;
// Exploded illustration only; does not change any manufacturing dimension.
display_gap=14;
first_color="#438b9b";
next_color="#e4a15d";
clip_color="#243e57";

module rack(role="single",layout="standalone",bays=bay_count) {
    filament_rack(role,width=rack_width,height=rack_height,depth=rack_depth,
        side_thickness=side_thickness,shelf_thickness=shelf_thickness,back_thickness=back_thickness,
        side_rail=side_rail,back_rail=back_rail,spine=spine_width,arm=arm_width,arm_angle=arm_angle,
        stack_lean=stack_lean,level_bottom=level_bottom,finish_edges=finish_edges,
        edge_style=edge_style,edge_size=edge_size,inside_round=inside_round,inside_bevel=inside_bevel,
        junction_radius=junction_radius,micro_features=micro_features,side_layout=layout,
        side_projection=side_projection,side_clearance=side_clearance,side_reinforcement=side_reinforcement,
        foot_lead_in=stack_foot_lead_in,virtual_top_grooves=virtual_top_grooves,
        bay_count=bays,fast_preview=false,
        label_position=label_position,label_face_height=label_face_height,
        label_width=label_width,label_height=label_height,
        label_recess_depth=label_recess_depth,label_face_thickness=label_face_thickness);
}
module service_pose() {
    if(orientation=="horizontal")
        move([rack_height,rack_depth,0]) xrot(90) zrot(90) children();
    else xrot(90-stack_lean) children();
}
module kit() {
    width=rack_block_width(rack_width,side_thickness,bay_count);
    first=assembly=="clips" ? "standalone" : "starter";
    next=assembly=="clips" ? "standalone" : assembly=="shared_wall" ? "extension" : "linked";
    service_pose() {
        color(first_color) rack("single",first);
        right(width+display_gap) color(next_color) rack("single",next);
        if(assembly=="clips") {
            reach=spine_width/2+3.25;
            move([width+display_gap/2,rack_height/2-2-(reach-1.88),rack_clip_z(rack_depth)])
                color(clip_color) rack_clip(reach=reach);
        }
    }
}
module role_view() {
    // Keep service pose, showing feet below and sockets on the upper shelf.
    service_pose() color(first_color) rack(variant,"standalone",1);
}
module edge_view() {
    // Actual shelf/front outside corner; flat cut faces are illustration crops.
    service_pose() color(first_color) intersection() {
        rack("top","standalone",1);
        move([-1,rack_height-24,rack_depth-28]) cube([20,30,34]);
    }
}
module reinforcement_view() {
    // Cut through the outer channel centre plane (X=1.15); retain the frame
    // behind that plane. Orange shows the VOID removed by channel cutters.
    zrot(90) {
        color(first_color) intersection() {
            rack("middle","standalone",1);
            move([1.15,-25,-25]) cube([2.1,270,270]);
        }
        if(micro_features!="none") color(next_color) intersection() {
            rack_reinforcement_channels("middle",micro_features,rack_width,rack_height,rack_depth,
                                         stack_lean,level_bottom);
            move([.85,-25,-25]) cube([.3,270,270]);
        }
    }
}
// Crops expose the existing label recess and backing without altering production geometry.
module label_view(detail=false,section=false) {
    service_pose() color(first_color)
        if(detail || section) intersection() {
            rack("middle","standalone",1);
            crop_depth=label_face_thickness+label_face_height+shelf_thickness;
            move([0,0,rack_depth-crop_depth])
                cube([section ? rack_width/2 : rack_width,
                      shelf_thickness+label_face_height+shelf_thickness,crop_depth+1]);
        }
        else rack("middle","standalone",bay_count);
}
catalog=[content_view("filament_rack_overview")];
contents(catalog=catalog,spacing=[500,500]) {
    view("filament_rack_overview") {
        if(scene=="kit") kit();
        else if(scene=="role") role_view();
        else if(scene=="edge") edge_view();
        else if(scene=="reinforcement") reinforcement_view();
        else if(scene=="label") label_view();
        else if(scene=="label_detail") label_view(detail=true);
        else if(scene=="label_section") label_view(section=true);
        else assert(false,"Unknown overview scene");
    }
}
