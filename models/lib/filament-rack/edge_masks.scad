include <BOSL2-master/std.scad>
include <BOSL2-master/masks.scad>
include <BOSL2-master/rounding.scad>

// Local contract: the silhouette is in XY and material extends into +Z.
// Paths are counterclockwise; material_side is +1 outside, -1 for a hole.
// This is one continuous rim mask, not a second finished body. Its section
// is BOSL2's edge-profile mask. Straight runs extrude that section unchanged;
// corners share their miter vertices, avoiding coincident arc/line cutter
// seams. Computing the edge frames once replaces repeated polygon offsets,
// validity/intersection searches and full-body offset_sweep triangulation.
// The supplied silhouette already owns the larger profile corner radii.
module rack_rim_mask(path,radii,size,style="round",material_side=1,steps=12) {
    mask_overlap=.02;
    raw_section=style=="round"
        ? let($fn=4*steps) mask2d_roundover(r=size,excess=mask_overlap)
        : [[-mask_overlap,-mask_overlap],[size,-mask_overlap],
           [size,0],[0,size],[-mask_overlap,size]];
    section=is_polygon_clockwise(raw_section) ? raw_section : reverse(raw_section);
    boundary=round_corners(path,radius=radii);
    inward=[for(i=idx(boundary))
        let(t=unit(select(boundary,i+1)-boundary[i])) [-t.y,t.x]];
    frames=[for(i=idx(boundary))
        let(a=select(inward,i-1),b=inward[i])
        material_side*(a+b)/(1+a*b)];
    // Shared indices make each straight/curved junction a single mesh edge.
    // Cross-section and perimeter both close; the resulting toroidal cutter
    // passes beyond the face and silhouette only on their non-material side.
    points=[for(p=section) for(i=idx(boundary))
        let(q=boundary[i]+p.x*frames[i]) [q.x,q.y,p.y]];
    n=len(boundary); m=len(section);
    faces=[for(j=[0:m-1],i=[0:n-1])
        let(a=j*n+i,b=j*n+(i+1)%n,c=((j+1)%m)*n+(i+1)%n,d=((j+1)%m)*n+i)
        each material_side>0 ? [[a,c,b],[a,d,c]] : [[a,b,c],[a,c,d]]];
    polyhedron(points=points,faces=faces,convexity=12);
}
