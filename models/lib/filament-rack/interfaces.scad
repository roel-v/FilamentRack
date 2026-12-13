include <BOSL2-master/std.scad>

// A single-level rack combines the leveled base with the closed upper face.
// Sideways lips/clip pockets are selected independently by side_layout.
function rack_variant_has_base(role) = in_list(role,["bottom","single"]);
function rack_variant_has_roof(role) = in_list(role,["top","single"]);
function rack_variant_has_feet(role) = in_list(role,["middle","top"]);
function rack_variant_has_sockets(role) = in_list(role,["bottom","middle"]);

// Source-derived interfaces, kept independent from body/cosmetic parameters.
// Side-by-side clips grip two four-mm lands; stacking uses four dovetail feet.
function rack_track_x(width) = [17.8464,width-17.8464];
function rack_stack_advance(height,lean) = height*tan(lean);
function rack_clip_z(depth) = depth*70.0766/219;

// X spans a foot, Y projects out of the shelf toward negative Y, and +Z is
// build direction on top/middle racks. The bedward axial end is local Z=0.
module rack_foot(foot_height=4.115,foot_width=12.3984,
                 foot_length=43.2831,dovetail_angle=30,lead_in=true) {
    buried_overlap=.02;
    cutter_overlap=.02;
    root_width=foot_width-2*foot_height*tan(dovetail_angle);
    assert(foot_height>0 && root_width>0 && foot_length>0);
    assert(!lead_in || foot_length>2*foot_height);
    // One end cutter, mirrored at the opposite end for matching 45-degree
    // tapers. Its overrun stays outside the foot; the shelf root stays square.
    module end_ramp_cut() {
        left(foot_width/2+cutter_overlap) yrot(90) zrot(90)
            linear_extrude(height=foot_width+2*cutter_overlap)
                polygon([[-foot_height-cutter_overlap,-cutter_overlap],
                    [0,-cutter_overlap],[0,0],
                    [-foot_height-cutter_overlap,foot_height+cutter_overlap]]);
    }
    difference() {
        linear_extrude(height=foot_length)
            polygon([[-foot_width/2,-foot_height],[foot_width/2,-foot_height],
                     [root_width/2,buried_overlap],[-root_width/2,buried_overlap]]);
        if(lead_in) {
            // Keep -Y <= Z <= foot_length+Y. Full projection remains in
            // the middle, from foot_height to foot_length-foot_height.
            end_ramp_cut();
            up(foot_length) zflip() end_ramp_cut();
        }
    }
}

module rack_feet(width,depth,foot_height=4.115,foot_width=12.3984,
                 foot_length=43.2831,dovetail_angle=30,lead_in=true) {
    for(x=rack_track_x(width),z=[depth*49.1431/219,depth*136.3694/219])
        move([x,0,z]) rack_foot(foot_height,foot_width,foot_length,dovetail_angle,lead_in);
}

module rack_sockets(width,height,depth,lean=5,socket_depth=4.2,
                    socket_width=12.6928,foot_length=43.2831) {
    cutter_overlap=.02;
    advance=rack_stack_advance(height,lean);
    front_slot_stagger=.1;
    lock_starts=[depth*49.1431/219+advance,depth*136.3694/219+advance+front_slot_stagger];
    entry_length=44.0431;
    entry_start=lock_starts[0]-entry_length;
    track_end=lock_starts[1]+foot_length;
    entry_angle=20; dovetail_angle=30;
    for(x=rack_track_x(width)) {
        // One continuous undercut, with two wide drop-in sections. A foot drops
        // through a wide section, then slides toward +Z underneath the lips.
        move([x,height,entry_start]) linear_extrude(height=track_end-entry_start)
            polygon([[-socket_width/2,-socket_depth],[socket_width/2,-socket_depth],
                [socket_width/2-(socket_depth+cutter_overlap)*tan(dovetail_angle),cutter_overlap],
                [-socket_width/2+(socket_depth+cutter_overlap)*tan(dovetail_angle),cutter_overlap]]);
        for(start=[for(lock_start=lock_starts) lock_start-entry_length])
            move([x,height,start]) linear_extrude(height=entry_length)
                polygon([[-socket_width/2,-socket_depth],[socket_width/2,-socket_depth],
                    [socket_width/2+(socket_depth+cutter_overlap)*tan(entry_angle),cutter_overlap],
                    [-socket_width/2-(socket_depth+cutter_overlap)*tan(entry_angle),cutter_overlap]]);
    }
}

// A ridge with sloping axial ends. Shared by the clip tooth and its mating recess.
module rack_snap_ridge(base_x,tip_x,centre_y,half_width,z_min,z_max,end_slope) {
    polyhedron(points=[
        [base_x,centre_y-half_width,z_min],[base_x,centre_y+half_width,z_min],
        [base_x,centre_y+half_width,z_max],[base_x,centre_y-half_width,z_max],
        [tip_x,centre_y,z_min+end_slope],[tip_x,centre_y,z_max-end_slope]],
        faces=[[0,3,2,1],[0,1,4],[3,5,2],[0,4,5,3],[1,2,5,4]],convexity=4);
}

module rack_clip_pocket(side_thickness,height,depth,spine=24,land=4) {
    cutter_overlap=.02;
    entry=(height-spine)/2;
    z=rack_clip_z(depth);
    pocket_length=24;
    detent_depth=1; detent_half_width=1; detent_centre_offset=2;
    detent_z_offset=1.5; detent_length=20; detent_end_slope=1;
    move([land,entry-cutter_overlap,z])
        cube([side_thickness-land+cutter_overlap,spine/2+cutter_overlap,pocket_length]);
    rack_snap_ridge(land+cutter_overlap,land-detent_depth,height/2-detent_centre_offset,
        detent_half_width,z+detent_z_offset,z+detent_z_offset+detent_length,detent_end_slope);
}

module rack_clip(throat=7.9,arm=2.5,back=3.25,reach=15.25,length=23) {
    inner=throat/2; outer=inner+arm;
    // One ordered, concave U profile; the cavity is open toward +Y.
    linear_extrude(height=length)
        polygon([[-outer,0],[outer,0],[outer,reach],[inner,reach],
                 [inner,back],[-inner,back],[-inner,reach],[-outer,reach]]);
    tooth_height=.95; tooth_y=reach-1.88; tooth_end=1.7;
    buried_overlap=.02;
    for(hand=[-1,1]) xscale(hand)
        rack_snap_ridge(inner+buried_overlap,inner-tooth_height,tooth_y,
                        tooth_height,tooth_end,length-tooth_end,tooth_height);
}
