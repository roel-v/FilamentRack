include <BOSL2-master/std.scad>
use <profiles.scad>

// X spans a single bay, Y is upright, Z points out the open front and is the
// native build direction. The plain YZ material profile owns the 45-degree
// support wedge; a separate BOSL2 mask owns only its X-running free front edge.
// See docs/dimensions/filament_rack.md for dimensions and untested fit status.
// The existing finished outline owns the shelf corner. Its front-plane
// tangent is the beginning of the real planar label face, including base lean.
function rack_label_flat_start(outside,position,height,depth) =
    let(front_y=[for(p=outside) if(approx(p[1],depth)) p[0]])
    position=="top" ? height-max(front_y) : min(front_y);

module rack_label_face(position,width,height,depth,side_thickness,shelf_thickness,
                       face_height,label_width,label_height,recess_depth,face_thickness,
                       finish_edges=true,edge_style="round",edge_size=2,flat_start=5,
                       side_join=[0,0]) {
    face_width=width-2*side_thickness;
    // Continue the same lip section across each inside-rim relief into its
    // retained frame. Open extension ends have no frame and no such allowance.
    join_x=side_thickness-side_join[0];
    joined_width=face_width+side_join[0]+side_join[1];
    border=max(2,finish_edges ? edge_size : 0);
    backing_min=1;
    cutter_overlap=.02;
    free_y=flat_start+face_height+(finish_edges ? edge_size : 0);
    ramp_height=free_y-shelf_thickness;
    root_y=min(flat_start,shelf_thickness)-shelf_thickness;
    assert(in_list(position,["bottom","top"]),"Unknown label position");
    assert(face_height>0 && face_height<(height-2*shelf_thickness)/2,
           "Label face height must fit within half the bay opening");
    assert(label_width>0 && label_width<=face_width-2*border,
           "Label width must leave a border on both sides of the bay");
    assert(label_height>0 && label_height<=face_height-2*border,
           "Label height must leave a border above and below the recess");
    assert(recess_depth>0 && face_thickness>=recess_depth+backing_min,
           "Label recess must leave at least 1 mm backing");
    assert(ramp_height>0,"Label face must extend into the bay opening");
    assert(depth-face_thickness-ramp_height>0,"Label support exceeds rack depth");
    assert(!finish_edges || (edge_size>=0 && edge_size<=face_thickness),
           "Label face thickness must accommodate the free-edge finish");

    module lower_label() {
        ramp_start=depth-face_thickness-ramp_height;
        difference() {
            // One ordered material section, extruded across the bay and its joins.
            // Its root overlaps the shelf; the caller trims it to the existing
            // outside profile, preserving the large shelf/front round or chamfer.
            right(join_x)
                rack_profile_prism([[root_y,ramp_start],[shelf_thickness,ramp_start],
                    [free_y,depth-face_thickness],[free_y,depth],[root_y,depth]],joined_width);
            // Adjacent faces are Y=free_y and Z=depth. Follow the lip across
            // its full joined width; the cap recedes as native print Z increases.
            // The mask's small excess is outside those visible nominal planes.
            if(finish_edges && edge_size>0) {
                // Extrude BOSL2's mask path directly, preserving its native
                // coordinates where the curved cap meets the frame's round.
                // A 2D Boolean quantizes those shared rim intersections.
                cap_mask=edge_style=="round"
                    ? mask2d_roundover(r=edge_size,excess=cutter_overlap)
                    : mask2d_chamfer(x=edge_size,y=edge_size,excess=cutter_overlap);
                move([join_x,free_y,depth])
                    rack_profile_prism([for(p=cap_mask) -p],joined_width);
            }
        }
    }
    if(position=="top") back(height) yflip() lower_label();
    else lower_label();
}

// Cut after uniting the label and body: the leveled base can otherwise fill
// the lower part of the pocket. Center within the actual flat face, excluding
// both the existing outside corner and the new free-edge finish.
module rack_label_recess(position,width,height,depth,flat_start,face_height,
                         label_width,label_height,recess_depth) {
    cutter_overlap=.02;
    module lower_recess() {
        move([(width-label_width)/2,flat_start+(face_height-label_height)/2,
              depth-recess_depth])
            cube([label_width,label_height,recess_depth+cutter_overlap]);
    }
    if(position=="top") back(height) yflip() lower_recess();
    else lower_recess();
}
