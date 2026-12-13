include <BOSL2-master/std.scad>
use <rack.scad>

// Full-height side frame with two shelf returns and a thin bed-contact base.
// X=0..side_thickness+return_width, Y=0..height, Z=0..depth (print build axis).
// Both complete windows and the side clip recess are retained unchanged.
// The original shelf strips at Y=0..shelf_thickness and its reflected interval
// brace the side through the full build height. The thick back is reduced to
// Z=0..bed_thickness between those strips. The opposite side is omitted.
// Dimensions and test purpose: docs/dimensions/filament_rack.md.
module filament_rack_side_round_coupon(width=84.2,height=220,depth=219,
                                      side_thickness=6.5,edge_radius=2,
                                      return_width=30,bed_thickness=1.2,
                                      shelf_thickness=5,back_thickness=10) {
    coupon_width=side_thickness+return_width;
    assert(return_width>0 && coupon_width<width-side_thickness,
           "Shelf returns must end before the opposite side frame");
    assert(bed_thickness>0 && bed_thickness<back_thickness,
           "The coupon base must be thinner than the source back panel");
    crop_overlap=.02;
    difference() {
        intersection() {
            // Reuse the actual rack profile and shelf lead-ins, with its
            // stacking hardware omitted from these non-mating test braces.
            filament_rack(variant="middle",width=width,height=height,depth=depth,
                side_thickness=side_thickness,shelf_thickness=shelf_thickness,
                back_thickness=back_thickness,finish_edges=true,edge_style="round",
                edge_size=edge_radius,inside_round=edge_radius,inside_bevel=0,
                include_stack_interfaces=false);
            // The positive-X plane alone clips material; all other overruns
            // are beyond the nominal body envelope.
            move([-crop_overlap,-crop_overlap,-crop_overlap])
                cube([coupon_width+crop_overlap,height+2*crop_overlap,depth+2*crop_overlap]);
        }
        // Reopen the spool bay down to the thin base. Extend only into the
        // discarded positive-X region and the already-empty bay above Z=10.
        // Keep the X=side_thickness and both shelf bearing planes exact.
        move([side_thickness,shelf_thickness,bed_thickness])
            cube([return_width+crop_overlap,height-2*shelf_thickness,
                  back_thickness-bed_thickness+crop_overlap]);
    }
}
