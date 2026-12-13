// Shared scene for the OpenSCAD and SCADMaxx entry points.
// Coordinates and all output IDs are unchanged; parameters belong to each entry point.
$fa=($preview && fast_preview) ? 12 : 4;
$fs=($preview && fast_preview) ? 1.2 : .4;
include <BOSL2-master/std.scad>
include <common/components.scad>
use <rack.scad>
use <interfaces.scad>
use <side_connections.scad>
use <side_round_coupon.scad>
use <side_joint_coupon.scad>

module body(role,match_inside_round=false,layout=side_layout,bays=bay_count) {
    filament_rack(role,width=rack_width,height=rack_height,depth=rack_depth,
        side_thickness=side_thickness,shelf_thickness=shelf_thickness,back_thickness=back_thickness,
        side_rail=side_rail,back_rail=back_rail,spine=spine_width,arm=arm_width,arm_angle=arm_angle,
        stack_lean=stack_lean,level_bottom=level_bottom,finish_edges=finish_edges,
        edge_style=match_inside_round ? "round" : edge_style,edge_size=edge_size,
        inside_bevel=match_inside_round ? 0 : inside_bevel,
        inside_round=match_inside_round ? edge_size : inside_round,
        junction_radius=junction_radius,micro_features=micro_features,
        side_layout=layout,side_clearance=side_clearance,side_reinforcement=side_reinforcement,
        foot_lead_in=stack_foot_lead_in,bay_count=bays,virtual_top_grooves=virtual_top_grooves,
        fast_preview=fast_preview,side_projection=side_projection,
        label_position=label_position,label_face_height=label_face_height,
        label_width=label_width,label_height=label_height,
        label_recess_depth=label_recess_depth,label_face_thickness=label_face_thickness);
}
module printable(role,match_inside_round=false) {
    filament_rack_print_pose(role,rack_height,stack_lean,level_bottom) body(role,match_inside_round);
}
module assembled() {
    // Service pose: Z upright, -Y open front. Top feet lock after the measured
    // longitudinal advance. A second lower rack demonstrates the side clip.
    xrot(90-stack_lean) {
        body("bottom",layout="standalone",bays=1);
        move([0,rack_height,rack_stack_advance(rack_height,stack_lean)]) body("top",layout="standalone",bays=1);
        right(rack_width) body("bottom",layout="standalone",bays=1);
        clip_reach=spine_width/2+3.25;
        move([rack_width,rack_height/2-2-(clip_reach-1.88),rack_clip_z(rack_depth)])
            rack_clip(reach=clip_reach);
    }
}

// Explicit top/middle/bottom/single IDs remain available to CLI/build exports.
// Intentionally omit them from the Customizer: interactive racks use variant.
catalog=[
    content_component("filament_rack_body", purpose="production",camera="--camera 42,108,110,65,0,35,834"),
    content_component("filament_rack_top", purpose="production",camera="--camera 42,108,110,65,0,35,834"),
    content_component("filament_rack_middle", purpose="production",camera="--camera 42,108,110,65,0,35,834"),
    content_component("filament_rack_bottom", purpose="production",camera="--camera 42,115,115,65,0,35,900"),
    content_component("filament_rack_single", purpose="production",camera="--camera 42,115,115,65,0,35,900"),
    content_component("filament_rack_inside_round", purpose="production",camera="--camera 42,108,110,65,0,35,834"),
    content_component("filament_rack_side_round_test", purpose="coupon",camera="--camera 18.25,110,109.5,65,0,55,820"),
    content_component("filament_rack_joint_lip_test", purpose="coupon",camera="--camera 12,4,30,65,0,210,200"),
    content_component("filament_rack_joint_socket_test", purpose="coupon",camera="--camera -3,9,30,65,0,30,200"),
    content_component("filament_rack_joint_pair_test", purpose="coupon",camera="--camera 24,9,30,65,0,30,280"),
    content_view("filament_rack_joint_fit_view",camera="--camera 10,9,30,65,0,35,220"),
    // Auto framing accommodates two blocks of any selected bay count.
    content_view("filament_rack_shared_row"),
    content_component("filament_rack_clip", purpose="production",camera="--camera 0,7.6,11.5,65,0,215,110"),
    content_view("filament_rack_assembly",camera="--camera 84,-105,215,70,0,30,1450")
];
contents(catalog=catalog,spacing=[rack_block_width(rack_width,side_thickness,bay_count)+25,rack_height+30]) {
    component("filament_rack_body") printable(variant);
    component("filament_rack_top") printable("top");
    component("filament_rack_middle") printable("middle");
    component("filament_rack_bottom") printable("bottom");
    component("filament_rack_single") printable("single");
    component("filament_rack_inside_round") printable(variant,true);
    component("filament_rack_side_round_test")
        filament_rack_side_round_coupon(return_width=coupon_return_width,
                                       bed_thickness=coupon_bed_thickness);
    component("filament_rack_joint_lip_test") filament_rack_joint_lip_test(joint_reinforcement,joint_projection);
    component("filament_rack_joint_socket_test") filament_rack_joint_socket_test(joint_clearance,joint_reinforcement,joint_projection);
    component("filament_rack_joint_pair_test") filament_rack_joint_pair_test(joint_clearance,joint_reinforcement,joint_projection);
    view("filament_rack_joint_fit_view") filament_rack_joint_fit_view(joint_clearance,joint_reinforcement,joint_projection);
    view("filament_rack_shared_row")
        xrot(90-stack_lean) {
            body(variant,layout="starter");
            right(rack_block_width(rack_width,side_thickness,bay_count)) body(variant,layout="extension");
        }
    component("filament_rack_clip") rack_clip(reach=spine_width/2+3.25);
    view("filament_rack_assembly") assembled();
}
