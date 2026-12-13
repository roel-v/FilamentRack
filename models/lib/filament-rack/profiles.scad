include <BOSL2-master/std.scad>
include <BOSL2-master/rounding.scad>

// Coordinate contract: X across the spool, Y up the stack, Z toward the open
// front. In the rack's print pose Z is also build height. Body origin is the
// intersection of the lower shelf outside plane and back outside plane.
// Profile coordinates below are [Y,Z]. Dimensions: docs/dimensions/filament_rack.md.

function rack_window_sharp(height, depth, side_rail, back_rail, spine, angle, front_return=10) =
    let(inner_y=(height-spine)/2, inner_front=depth-front_return)
    [[side_rail,back_rail], [inner_y,back_rail],
     [inner_y,inner_front-(inner_y-side_rail)*tan(angle)], [side_rail,inner_front]];

function rack_outer_sharp(height, depth, side_rail, spine, arm, angle, floor_angle=0, front_return=10) =
    let(inner_y=(height-spine)/2,
        valley=depth-front_return-(inner_y-side_rail)*tan(angle)+arm/cos(angle),
        shoulder=inner_y-(depth-valley)/tan(angle),
        lean=tan(floor_angle),
        floor_back=[height*lean*lean/(1+lean*lean), -height*lean/(1+lean*lean)])
    [floor_back, [height,0], [height,depth], [height-shoulder,depth],
     [height-inner_y,valley], [inner_y,valley], [shoulder,depth], [-depth*lean,depth]];

// Pass 2 owns these continuous profile transitions. The structural functions
// above contain no rounding. Changing finish_edges never changes the interfaces.
// A straight bevel tangent to the original arc at its midpoint preserves the
// corner's bisector cut depth. Using the radius as a chamfer setback instead
// would cut farther into the thin shelves. Profile corners 0,1,2,7 are the
// X-running shelf/back and shelf/front edges; the V transitions stay circular.
function rack_outline_corner(path, index, radius) =
    let(corner=path[index],
        toward_previous=unit(path[(index+len(path)-1)%len(path)]-corner),
        toward_next=unit(path[(index+1)%len(path)]-corner),
        half_angle=vector_angle(toward_previous,toward_next)/2,
        setback=radius*(1/sin(half_angle)-1)/cos(half_angle))
    [corner+setback*toward_previous,corner+setback*toward_next];

function rack_outline_radii(floor=false, lower_back=7, upper_back=10,
                             shelf_tip=5, arm_transition=16, floor_tip=10) =
    [lower_back,upper_back,shelf_tip,arm_transition,arm_transition,
     arm_transition,arm_transition,floor ? floor_tip : shelf_tip];

function rack_outline_finish_spec(path, floor=false, lower_back=7, upper_back=10,
                             shelf_tip=5, arm_transition=16, floor_tip=10,
                             edge_style="round") =
    let(radii=rack_outline_radii(floor,lower_back,upper_back,shelf_tip,arm_transition,floor_tip),
        shelf_corners=[0,1,2,7])
    edge_style=="round" ? [path,radii] :
    let(beveled_path=[for(i=idx(path)) each in_list(i,shelf_corners)
            ? rack_outline_corner(path,i,radii[i]) : [path[i]]],
        remaining_radii=[for(i=idx(path)) each in_list(i,shelf_corners) ? [0,0] : [radii[i]]])
    [beveled_path,remaining_radii];
function rack_finish_outline(path, floor=false, lower_back=7, upper_back=10,
                             shelf_tip=5, arm_transition=16, floor_tip=10,
                             edge_style="round") =
    let(spec=rack_outline_finish_spec(path,floor,lower_back,upper_back,shelf_tip,
                                    arm_transition,floor_tip,edge_style))
    round_corners(spec[0],radius=spec[1]);
function rack_window_radii(back_corner=14,spine_corner=20,front_corner=12) =
    [back_corner,back_corner,spine_corner,front_corner];
function rack_finish_window(path, back_corner=14, spine_corner=20, front_corner=12) =
    round_corners(path, radius=rack_window_radii(back_corner,spine_corner,front_corner));

// XY missing-material section of a Z-running cosmetic seam. Local Y=0 is
// the upper shelf surface, -Y cuts into it. Two touching convex edge rounds
// reproduce a real joint's valley; a semicircular trough would not match it.
function rack_top_seam_profile(size, style, outside_overlap) =
    let(quarter_steps=max(1,ceil(segs(size)/4)),
        valley=style=="chamfer" ? [[-size,0],[0,-size],[size,0]] : concat(
            [for(step=[0:quarter_steps])
                let(angle=90*(1-step/quarter_steps))
                [-size+size*cos(angle),-size+size*sin(angle)]],
            [for(step=[1:quarter_steps])
                let(angle=90*step/quarter_steps)
                [size-size*cos(angle),-size+size*sin(angle)]]))
    concat(valley,[[size,outside_overlap],[-size,outside_overlap]]);

module rack_profile_extrude(width) {
    // Local extrusion Z -> rack X, local profile X/Y -> rack Y/Z.
    yrot(90) zrot(90) linear_extrude(height=width,convexity=12) children();
}

// A constant-section prism with the original floating-point profile vertices.
// Native polyhedron caps avoid both 2D CSG quantization and the attachment /
// region processing of a general-purpose sweep.
module rack_profile_prism(path,width) {
    outline=is_polygon_clockwise(path) ? reverse(path) : path;
    n=len(outline);
    points=[for(x=[0,width],p=outline) [x,p.x,p.y]];
    faces=concat([[for(i=[0:n-1]) i],[for(i=[n-1:-1:0]) n+i]],
        [for(i=[0:n-1]) [i,n+i,n+(i+1)%n,(i+1)%n]]);
    polyhedron(points=points,faces=faces,convexity=12);
}
