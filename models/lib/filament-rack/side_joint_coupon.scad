include <BOSL2-master/std.scad>
use <side_connections.scad>
use <rack.scad>

// Coupons share the rack's flush lip, pocket and internal reinforcement.
// X insertion, Y stacking, Z build. Mating plane X=0. No added root pad.
module filament_rack_joint_lip_test(reinforcement=true,projection=4) {
    assert(projection>=4 && projection<=6,"Coupon projection must be 4..6 mm");
    shelf_thickness=5;
    body_length=32;
    body_height=60;
    joint_start=12;
    difference() {
        union() {
            cube([body_length,shelf_thickness,body_height]);
            move([0,shelf_thickness/2,joint_start]) rack_side_lip(reach=projection);
        }
        if(reinforcement)
            move([0,shelf_thickness/2,joint_start]) rack_side_lip_channel(reach=projection);
    }
}

module filament_rack_joint_socket_test(clearance=.2,reinforcement=true,projection=4) {
    assert(clearance>=0 && clearance<=.4,"Coupon clearance must be 0..0.4 mm");
    frame_thickness=6.5;
    shelf_return=2;
    patch_width=18;
    body_height=60;
    joint_start=12;
    rack_width=84.2;
    rack_depth=219;
    // Literal crop keeps the real outside R2 rim around the pocket mouth.
    crop_start=rack_side_lip_starts(rack_depth)[0]-joint_start;
    // Evaluate the crop before F5 composition so discarded rack faces cannot
    // z-fight with the other specimen in the paired preview.
    move([-rack_width,0,-crop_start]) render(convexity=12) intersection() {
        filament_rack(variant="middle",side_layout="starter",side_clearance=clearance,
            side_projection=projection,
            side_reinforcement=reinforcement,inside_round=2,junction_radius=1.5,
            include_stack_interfaces=false,micro_features="none");
        // Keep the adjacent shelf corner, rather than cutting exactly along
        // the curved bay/frame tangent and leaving coincident boundary slivers.
        move([rack_width-frame_thickness-shelf_return,0,crop_start])
            cube([frame_thickness+shelf_return,patch_width,body_height]);
    }
}

module filament_rack_joint_pair_test(clearance=.2,reinforcement=true,projection=4) {
    body_length=32;
    frame_thickness=6.5;
    shelf_return=2;
    bed_gap=12;
    // Two separate printable solids, upright in the rack's middle/top pose.
    filament_rack_joint_lip_test(reinforcement,projection);
    right(body_length+bed_gap+frame_thickness+shelf_return)
        filament_rack_joint_socket_test(clearance,reinforcement,projection);
}

module filament_rack_joint_fit_view(clearance=.2,reinforcement=true,projection=4) {
    filament_rack_joint_lip_test(reinforcement,projection);
    filament_rack_joint_socket_test(clearance,reinforcement,projection);
}
