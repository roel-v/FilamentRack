include <BOSL2-master/std.scad>

// Rack axes: X lateral insertion, Y stacking, Z toward front/build direction.
// A lip points toward -X from its attachment plane; its pocket opens at X=0.
// Both stay within the 5-mm shelf envelope. No external root pad or latch.
// Provisional dimensions and clearances: docs/dimensions/filament_rack.md.
function rack_side_lip_reach() = 4;
function rack_side_lip_thickness() = 3;
function rack_side_lip_length() = 40;
function rack_side_lip_starts(depth) =
    let(end_setback=24) [end_setback,depth-end_setback-rack_side_lip_length()];
function rack_side_ramp_angle() = 50;
function rack_side_roof_angle() = 55;
function rack_side_root_run() = 2.5;
function rack_bay_pitch(width,side) = width-side;
function rack_block_width(width,side,bays=1) = width+(bays-1)*rack_bay_pitch(width,side);
function rack_side_body_width(layout,width,side,bays=1) =
    rack_block_width(width,side,bays)-(layout=="extension" ? side : 0);

module rack_side_lip_envelope(x_min,x_max,clearance=0,thickness=rack_side_lip_thickness()) {
    half_width=thickness/2+clearance;
    ramp_angle=rack_side_ramp_angle();
    roof_angle=rack_side_roof_angle();
    ramp_slope=tan(ramp_angle);
    roof_slope=tan(roof_angle);
    ramp_clearance=clearance/cos(ramp_angle);
    roof_clearance=clearance/cos(roof_angle);
    function station(x) = [
        [x,-half_width,-x*ramp_slope-ramp_clearance],
        [x, half_width,-x*ramp_slope-ramp_clearance],
        [x, half_width,rack_side_lip_length()+roof_clearance-half_width*roof_slope],
        [x,0,rack_side_lip_length()+roof_clearance],
        [x,-half_width,rack_side_lip_length()+roof_clearance-half_width*roof_slope]
    ];
    polyhedron(points=concat(station(x_min),station(x_max)),
        faces=concat([[0,1,2,3,4],[9,8,7,6,5]],
            [for(i=[0:4]) [i+5,(i+1)%5+5,(i+1)%5,i]]),convexity=6);
}

module rack_side_channel(x_min,x_max,z_min,z_max) {
    channel_radius=.3;
    hull() for(x=[x_min,x_max],z=[z_min,z_max])
        move([x,0,z]) sphere(r=channel_radius,$fn=16);
}

module rack_side_lip(root_overlap=.02,thickness=rack_side_lip_thickness(),reach=rack_side_lip_reach()) {
    rack_side_lip_envelope(-reach,root_overlap,thickness=thickness);
}

module rack_side_pocket(clearance=.2,thickness=rack_side_lip_thickness(),reach=rack_side_lip_reach()) {
    cutter_overlap=.02;
    rack_side_lip_envelope(-reach-clearance,cutter_overlap,clearance,thickness);
}

module rack_side_lip_channel(thickness=rack_side_lip_thickness(),reach=rack_side_lip_reach()) {
    end_skin_axis=1.15;
    end_margin=2;
    ramp_height=reach*tan(rack_side_ramp_angle());
    roof_height=thickness/2*tan(rack_side_roof_angle());
    rack_side_channel(-reach+end_skin_axis,rack_side_root_run(),
        ramp_height+end_margin,rack_side_lip_length()-roof_height-end_margin);
}

module rack_side_pocket_channel(side=6.5,reach=rack_side_lip_reach(),clearance=.2) {
    back_skin_axis=1.15;
    pocket_ligament=.85;
    channel_radius=.3;
    end_margin=2;
    // A deeper pocket moves its backing cavity into the existing shelf.
    // Keep its near face 0.85 mm behind the pocket; never open the channel
    // into the recess. The shelf contains it without adding a bay-side pad.
    channel_depth=max(side-back_skin_axis,reach+clearance+pocket_ligament+channel_radius);
    rack_side_channel(-channel_depth,-channel_depth,
        end_margin,rack_side_lip_length()-end_margin);
}

module rack_side_stations(x,height,depth,shelf) {
    for(y=[shelf/2,height-shelf/2],z=rack_side_lip_starts(depth))
        move([x,y,z]) children();
}
