include <BOSL2-master/std.scad>
use <interfaces.scad>

// Experimental negative geometry: enclosed narrow channels induce local
// perimeter loops. They add no external ribs and make no strength guarantee.
// Rack coordinates: X across spool, Y stacking direction, Z open-front/build
// direction. Keep connector bearing surfaces and both window rims unchanged.
// Dimensions and their design assumptions: docs/dimensions/filament_rack.md.
// Each channel is an intentional enclosed cavity (an inward-oriented boundary
// shell), not a disconnected piece of printable material.

module rack_reinforcement_channels(role="middle",layout="junctions",width=84.2,
                                   height=220,depth=219,lean=5,level_bottom=true) {
    channel_width=.6;
    skin_ligament=.85;
    slot_length=6;
    skin_axis=skin_ligament+channel_width/2;
    end_setback=12;
    front_setback=14;
    junction_y=9;
    clip_y=height/2+7;
    clip_margin=10;
    socket_half_width=12.6928/2;
    connector_margin=1.5;
    connector_z_min=40;
    connector_z_max=190;
    arm_probe_y=[40,65];
    arm_margin=4;
    arm_width=24;
    arm_angle=38;
    front_return=10;
    side_rail=15;
    spine=24;
    valley=depth-front_return-((height-spine)/2-side_rail)*tan(arm_angle)
           +arm_width/cos(arm_angle);

    // Hull of four small spheres gives a closed narrow slot with rounded ends.
    // The closing roof bridges only channel_width, including the tilted floor.
    module channel(a,b,length=slot_length,along_x=false) {
        r=channel_width/2;
        half_straight=(length-channel_width)/2;
        hull() for(p=[a,b],s=[-1,1])
            move(p+(along_x ? [s*half_straight,0,0] : [0,s*half_straight,0]))
                sphere(r=r,$fn=16);
    }
    module side_channel(y,z_min,z_max) {
        for(x=[skin_axis,width-skin_axis])
            channel([x,y,z_min],[x,y,z_max]);
    }
    module shelf_channel(x,upper,z_min,z_max,length=channel_width) {
        floor_lean=rack_variant_has_base(role) && level_bottom && !upper ? tan(lean) : 0;
        y_offset=upper ? height-skin_axis : skin_axis;
        channel([x,y_offset-z_min*floor_lean,z_min],
                [x,y_offset-z_max*floor_lean,z_max],length,along_x=true);
    }

    // M1: both side-to-shelf junctions and the material beside each snap pocket.
    for(y=[junction_y,height-junction_y])
        side_channel(y,end_setback,depth-front_setback);
    side_channel(clip_y,rack_clip_z(depth)-clip_margin,
                 rack_clip_z(depth)+24+clip_margin);
    // Adjacent to (not through) the measured foot/socket bearing footprints.
    for(upper=[false,true])
        if((upper && rack_variant_has_sockets(role)) || (!upper && rack_variant_has_feet(role)))
            for(track=rack_track_x(width),s=[-1,1])
                shelf_channel(track+s*(socket_half_width+connector_margin),
                              upper,connector_z_min,connector_z_max);

    if(layout=="faces") {
        // M2: additional face backing on the centre spines, diagonal arms and
        // the broad shelf panels. Arm intervals remain inside the solid web.
        side_channel(height/2,end_setback,valley-arm_margin);
        for(y=arm_probe_y,mirror_y=[false,true]) {
            window_roof=depth-front_return-(y-side_rail)*tan(arm_angle);
            side_channel(mirror_y ? height-y : y,window_roof+arm_margin,
                         min(depth-arm_margin,window_roof+arm_width/cos(arm_angle)-arm_margin));
        }
        // Keep the complete slots in the central band between socket tracks.
        for(upper=[false,true],fraction=[.38,.5,.62])
            shelf_channel(width*fraction,upper,end_setback,depth-front_setback,slot_length);
    }
}
