include <BOSL2-master/std.scad>
include <BOSL2-master/rounding.scad>
use <profiles.scad>
use <edge_masks.scad>
use <interfaces.scad>
use <reinforcement.scad>
use <side_connections.scad>
use <labels.scad>

/* Native reconstruction of GraysonTidbury's Perfect Filament Storage, BY-NC.
 * No imported manufacturing mesh. See docs/provenance/filament_rack.md.
 *
 * Pass 1: sharp named profiles + feet, sockets and clip pockets.
 * Pass 2: profile corner radii and the regular outside-face edge network.
 * One plain profile extrusion owns the body. Local BOSL2 profile masks own
 * its axial rims; shelf lead-ins are separate, explicitly bounded cutters.
 */
module filament_rack(variant="middle",width=84.2,height=220,depth=219,
                     side_thickness=6.5,shelf_thickness=5,back_thickness=10,
                     side_rail=15,back_rail=20,spine=24,arm=24,arm_angle=38,
                     stack_lean=5,level_bottom=true,finish_edges=true,
                     edge_style="round",edge_size=2,inside_bevel=0,inside_round=0,
                     include_stack_interfaces=true,junction_radius=0,micro_features="none",
                     side_layout="standalone",side_clearance=.2,side_reinforcement=true,
                     foot_lead_in=true,bay_count=1,virtual_top_grooves=false,fast_preview=false,
                     side_projection=4,label_position="none",label_face_height=20,
                     label_width=50,label_height=12,label_recess_depth=.6,
                     label_face_thickness=3) {
    // Preview detail is opt-in from the scene and can never simplify an F6
    // render/export. Keep all visible interfaces and their nominal sizes.
    preview_fast=$preview && fast_preview;
    edge_steps=preview_fast ? 4 : 12;
    assert(in_list(variant,["top","middle","bottom","single"]),"Unknown rack variant");
    assert(in_list(edge_style,["round","chamfer"]),"Unknown edge style");
    assert(in_list(side_layout,["standalone","starter","linked","extension"]),"Unknown side layout");
    assert(in_list(bay_count,[1,2,3]),"Bay count must be 1, 2 or 3");
    assert(in_list(label_position,["none","bottom","top"]),"Unknown label position");
    connected=side_layout!="standalone";
    open_side=side_layout=="extension";
    has_lips=in_list(side_layout,["linked","extension"]);
    removed_width=open_side ? side_thickness : 0;
    bay_pitch=rack_bay_pitch(width,side_thickness);
    block_width=rack_block_width(width,side_thickness,bay_count);
    stepped_top=rack_variant_has_roof(variant) && connected;
    roof_shift=stepped_top ? side_thickness/2 : 0;
    roof_base=height-shelf_thickness;
    roof_ledge=roof_base-side_clearance;
    roof_left=removed_width-(has_lips ? roof_shift : 0);
    roof_right=block_width-roof_shift;
    // One nominal nozzle-width skin below the deepest decorative seam and
    // above the shelf underside; the lip fits between those protected skins.
    top_joint_skin=.4;
    top_lip_thickness=min(rack_side_lip_thickness(),
        shelf_thickness-edge_size-2*(side_clearance+top_joint_skin));
    top_lip_y=roof_base+top_joint_skin+side_clearance+top_lip_thickness/2;
    assert(!stepped_top || top_lip_thickness>=3*top_joint_skin,
           "Top joint needs at least three nominal nozzle widths of lip thickness; reduce Edge size");
    assert(!connected || (width==84.2 && height==220 && depth==219 &&
        side_thickness==6.5 && shelf_thickness==5 && in_list(stack_lean,[0,5])),
        "Side connections require default body dimensions and 0 or 5 degree lean");
    assert(side_clearance>=0 && side_clearance<=.4);
    assert(side_projection>=4 && side_projection<=6,"Side projection must be 4..6 mm");
    assert(width>2*side_thickness+36 && side_thickness>4,"Insufficient width or clip land");
    assert(shelf_thickness>4.2 && back_thickness<back_rail,"Socket/back thickness invalid");
    assert(height>190 && depth>200 && spine>=24,"Dimensions too small for recovered interfaces");
    assert(inside_round>=0 && (inside_round==0 || inside_bevel==0),
           "Choose either an inside round or an inside bevel");
    assert(junction_radius>=0 && junction_radius<shelf_thickness);
    assert(in_list(micro_features,["none","junctions","faces"]));
    assert(micro_features=="none" ||
           (width==84.2 && height==220 && depth==219 && side_thickness==6.5 &&
            shelf_thickness==5 && back_thickness==10 && side_rail==15 &&
            back_rail==20 && spine==24 && arm==24 && arm_angle==38 && in_list(stack_lean,[0,5])),
           "Microfeatures require default body dimensions and 0 or 5 degree lean");
    inside_size=max(inside_round,inside_bevel);
    top_seams_enabled=virtual_top_grooves && rack_variant_has_roof(variant) && finish_edges && bay_count>1 && edge_size>0;
    assert(edge_size>=0 && inside_bevel>=0 && edge_size+inside_size<side_thickness,
           "Edge treatments consume the side frame");
    assert(bay_count==1 || 2*inside_size<side_thickness,
           "Inside edge treatments consume a shared frame");
    assert(!top_seams_enabled || edge_size<shelf_thickness,
           "Virtual top grooves must leave material below the upper shelf");
    floor_angle=rack_variant_has_base(variant) && level_bottom ? stack_lean : 0;
    outside_sharp=rack_outer_sharp(height,depth,side_rail,spine,arm,arm_angle,floor_angle);
    window_sharp=rack_window_sharp(height,depth,side_rail,back_rail,spine,arm_angle);
    outside=finish_edges ? rack_finish_outline(outside_sharp,floor_angle!=0,edge_style=edge_style) : outside_sharp;
    label_flat_start=rack_label_flat_start(outside,label_position,height,depth);
    outside_spec=rack_outline_finish_spec(outside_sharp,floor_angle!=0,edge_style=edge_style);
    window=finish_edges ? rack_finish_window(window_sharp) : window_sharp;
    paired_window=[for(p=window) [height-p.x,p.y]];
    cutter_overlap=.02;
    // Fill the removed inside-rim width at label/frame joins. The additional
    // overlap is buried inside the frame, never beyond a visible outside edge.
    label_join=finish_edges && inside_size>0 ? inside_size+cutter_overlap : 0;
    lip_bevel=3;
    bay_top=depth+cutter_overlap;

    module side_interfaces(x,kind) {
        for(upper=[false,true],z=rack_side_lip_starts(depth)) {
            shifted=stepped_top && upper;
            thickness=shifted ? top_lip_thickness : rack_side_lip_thickness();
            move([x-(shifted ? roof_shift : 0),
                  upper ? (shifted ? top_lip_y : height-shelf_thickness/2) : shelf_thickness/2,z]) {
                if(kind=="lip")
                    rack_side_lip(root_overlap=(finish_edges ? edge_size : 0)+cutter_overlap,
                                  thickness=thickness,reach=side_projection);
                else if(kind=="pocket") rack_side_pocket(side_clearance,thickness,side_projection);
                else if(kind=="lip_channel") rack_side_lip_channel(thickness,side_projection);
                else if(kind=="pocket_channel") rack_side_pocket_channel(side_thickness,side_projection,side_clearance);
            }
        }
    }

    module window_rim_masks(size,style) {
        for(paired=[false,true])
            right(paired ? height : 0) xscale(paired ? -1 : 1)
                rack_rim_mask(window_sharp,rack_window_radii(),size,style,-1,edge_steps);
    }

    module end_rim_masks(x,hand,windows=true) {
        right(x) xscale(hand ? -1 : 1) yrot(90) zrot(90) {
            rack_rim_mask(outside_spec[0],outside_spec[1],edge_size,edge_style,steps=edge_steps);
            if(windows) window_rim_masks(edge_size,edge_style);
        }
    }

    // Z-running roof seams have one owner and one constant XY section.
    // At either X-running roof/back or roof/front corner, the silhouette
    // clips this groove to zero just as it does between fused bays. Carrying
    // an end-face rim around that corner would create a deeper, wider notch.
    module roof_seam_cut(x) {
        move([x,height,-cutter_overlap])
            linear_extrude(height=depth+2*cutter_overlap)
                polygon(rack_top_seam_profile(edge_size,edge_style,cutter_overlap));
    }

    // Material/void divider in YZ, constant in X. Both mating parts use this
    // same rear-root profile, separated in Y by side_clearance. Round mode
    // carries the seat smoothly into the roof underside rather than leaving
    // a 45-degree facet on the exposed frame. Its whole transition stays in
    // the back panel; the rectangular box envelope is unchanged.
    module roof_zone(x_start,x_end,upper,level) {
        root_radius=back_thickness;
        root_steps=max(1,ceil(segs(root_radius)/4));
        // The single variant combines this roof with the bottom's tilted
        // floor/back. Cover its full YZ envelope when trimming the incoming
        // roof projection; a Z=0/Y=0 limit leaves a colliding base strip.
        mask_y_min=min([for(p=outside_sharp) p.x])-cutter_overlap;
        mask_z_min=min([for(p=outside_sharp) p.y])-cutter_overlap;
        root=finish_edges && edge_style=="round"
            ? concat([[level-root_radius,mask_z_min]],
                [for(step=[0:root_steps])
                    let(angle=90*step/root_steps)
                    [level-root_radius+root_radius*sin(angle),
                     root_radius*(1-cos(angle))]])
            : [[level-back_thickness+mask_z_min,mask_z_min],
               [level,back_thickness]];
        right(x_start)
            rack_profile_prism(upper
                ? concat(root,[[level,depth+cutter_overlap],
                   [height+cutter_overlap,depth+cutter_overlap],
                   [height+cutter_overlap,mask_z_min]])
                : concat([[mask_y_min,mask_z_min]],root,
                    [[level,depth+cutter_overlap],
                     [mask_y_min,depth+cutter_overlap]]),width=x_end-x_start);
    }

    // XY material boundary: lower frame ends at the original block plane;
    // the roof meets its neighbour at the centre of that intact divider.
    // An incoming roof projects over a ledge lowered by side_clearance.
    // Within the existing back panel, the root starts on the bed and narrows
    // toward the roof underside. The adjacent frame backs its X projection.
    // The cavity subtraction below preserves the original rectangular bay.
    module body_envelope() {
        difference() {
            // Keep the extrusion and rim vertices in the same precision domain:
            // a 2D CSG region would quantize the hole contours before extrusion.
            difference() {
                right(roof_left) rack_profile_prism(outside,block_width-roof_left);
                right(roof_left-cutter_overlap) {
                    rack_profile_prism(window,block_width-roof_left+2*cutter_overlap);
                    rack_profile_prism(reverse(paired_window),block_width-roof_left+2*cutter_overlap);
                }
            }
            if(stepped_top) {
                if(has_lips)
                    roof_zone(roof_left-cutter_overlap,removed_width,false,roof_base);
                roof_zone(roof_right,block_width+cutter_overlap,true,roof_ledge);
            }
            if(finish_edges && edge_size>0) {
                if(!stepped_top) {
                    end_rim_masks(removed_width,0);
                    end_rim_masks(block_width,1);
                } else {
                    if(has_lips) {
                        intersection() {
                            end_rim_masks(removed_width,0);
                            roof_zone(roof_left-cutter_overlap,block_width+cutter_overlap,false,roof_base);
                        }
                        intersection() {
                            roof_seam_cut(roof_left);
                            roof_zone(roof_left-cutter_overlap,block_width+cutter_overlap,true,roof_base);
                        }
                    } else end_rim_masks(removed_width,0);
                    // This rim lies wholly beyond roof_right: the top-lip
                    // skin constraint limits edge_size below roof_shift.
                    // Its parent already ends at the seat. Clipping the mask
                    // against that same curved seat duplicates coplanar caps.
                    end_rim_masks(block_width,1);
                    intersection() {
                        roof_seam_cut(roof_right);
                        roof_zone(roof_left-cutter_overlap,block_width+cutter_overlap,true,roof_ledge);
                    }
                }
            }
        }
    }

    // YZ front perimeter: each bay-facing frame edge has one mask owner.
    // End frames select their inside face; internal frames select both.
    module front_edge_cut(hands=[0,1]) {
        mask_margin=2*inside_size+cutter_overlap;
        corner_transition=inside_bevel>0 && junction_radius>0;
        shelf_root=inside_round>0 || corner_transition
            ? shelf_thickness+junction_radius : shelf_thickness-lip_bevel;
        // Rounded junctions meet their dedicated front-cap mask at tangency.
        // Without a fillet, the bevel terminates on the shelf lead-in plane.
        end_miters=[[shelf_root,depth],
            [height/2,depth-height/2+shelf_root],
            [height-shelf_root,depth],
            [height-shelf_root,depth+mask_margin],
            [shelf_root,depth+mask_margin]];
        bay_limits=[[shelf_root,back_thickness],
            [height-shelf_root,back_thickness],
            [height-shelf_root,depth+mask_margin],
            [shelf_root,depth+mask_margin]];
        intersection() {
            union() for(hand=hands)
                right(hand*side_thickness) xscale(hand ? -1 : 1) yrot(90) zrot(90)
                    rack_rim_mask(outside_spec[0],outside_spec[1],inside_size,
                        inside_round>0 ? "round" : "chamfer",steps=edge_steps);
            // Axial overrun lies in the empty bays; the corner mask owns the
            // curved junction rather than leaving its front cap unfinished.
            left(cutter_overlap) rack_profile_extrude(side_thickness+2*cutter_overlap)
                region(corner_transition ? bay_limits : intersection(end_miters,bay_limits));
        }
    }

    // A local front-cap mask follows the existing quarter-circle junction.
    // Its setback changes from the side bevel to the shelf's lead-in.
    module front_junction_cut() {
        n=max(4,ceil(segs(junction_radius)/4));
        points=[for(i=[0:n]) let(a=180+90*i/n,
                    s=inside_size+(lip_bevel-inside_size)*i/n,
                    v=[cos(a),sin(a)], p=junction_radius*v,
                    q=(junction_radius+s)*v)
            each [[p.x,p.y,depth-s],[q.x,q.y,depth],
                  [q.x,q.y,depth+cutter_overlap],[p.x,p.y,depth+cutter_overlap]]];
        faces=concat([[3,2,1,0]],
            [for(i=[0:n-1],j=[0:3]) each
                [[4*i+j,4*i+(j+1)%4,4*(i+1)+(j+1)%4],
                 [4*i+j,4*(i+1)+(j+1)%4,4*(i+1)+j]]],
            [[4*n,4*n+1,4*n+2,4*n+3]]);
        polyhedron(points=points,faces=faces,convexity=4);
    }

    module body_structure() {
        difference() {
            // One continuous envelope across the retained width. Connected
            // tops shift its roof ends onto the neighbouring divider centres.
            // The finite-width spool bay is the main axis-varying feature: it leaves
            // one shared frame between bays, the back, and both shelves.
            // Collapse the local mask Boolean tree for F5. Without this,
            // OpenCSG distributes every roof selector over every rim mask.
            render(convexity=12) body_envelope();
            // Extend the cavity beyond an open side: no remnant of its former
            // corner fillets may project into the rectangular box envelope.
            for(bay=[0:bay_count-1]) {
                bay_left=open_side && bay==0 ? -cutter_overlap : side_thickness;
                cavity_width=width-side_thickness-bay_left;
                cavity=rect([cavity_width,height-2*shelf_thickness],
                            rounding=junction_radius,anchor=LEFT+FWD);
                // Use the very same divider plane expression as its rim
                // masks. In the open first bay, adding a negative crop offset
                // to a widened rectangle otherwise leaves a numerical skin.
                cavity_at_bay=[for(p=cavity)
                    [approx(p.x,cavity_width) ? (bay+1)*bay_pitch
                                             : bay*bay_pitch+bay_left+p.x,
                     shelf_thickness+p.y]];
                up(back_thickness) zrot(-90) yrot(-90)
                    rack_profile_prism(cavity_at_bay,bay_top-back_thickness);
            }
            // Integral side joints replace the separate clip on every retained
            // frame of starter/linked/extension parts, including row end faces.
            if(!connected) {
                rack_clip_pocket(side_thickness,height,depth,spine);
                right(block_width) xflip() rack_clip_pocket(side_thickness,height,depth,spine);
            }
            if(finish_edges) {
                // Virtual and stepped real top seams share the divider
                // centreline. The fused body stays continuous below the cut.
                // The outer profile trims the constant Z extrusion at both
                // ends, fading the groove into the front/back corner finish.
                if(top_seams_enabled)
                    for(seam=[1:bay_count-1])
                        roof_seam_cut(seam*bay_pitch+side_thickness/2);
                // These X-running lead-ins belong only to the shelf-facing
                // opening, between the two side frames, not the bearing faces.
                for(bay=[0:bay_count-1])
                right(bay*bay_pitch+side_thickness) rack_profile_extrude(width-2*side_thickness) {
                    polygon([[shelf_thickness-lip_bevel,depth],
                        [shelf_thickness,depth],[shelf_thickness,depth-lip_bevel]]);
                    polygon([[height-shelf_thickness+lip_bevel,depth],
                        [height-shelf_thickness,depth],[height-shelf_thickness,depth-lip_bevel]]);
                }
                // Independent owner of the spool-facing window rims. The
                // BOSL2 mask profile mirrors the outside R2 edge when the
                // inside and outside radii are equal. Standalone clip lands remain
                // at their measured coordinates; no round is applied to them.
                if(inside_size>0) for(bay=[0:bay_count-1],hand=[0,1])
                    if((bay==0 && hand==0 && !open_side) || (bay==bay_count-1 && hand==1))
                    right(bay*bay_pitch+(hand ? width : 0)) xscale(hand ? -1 : 1)
                        right(side_thickness) xflip() yrot(90) zrot(90)
                            window_rim_masks(inside_size,inside_round>0 ? "round" : "chamfer");
                // Each mask removes only its rim; the plain profile extrusion
                // already owns the through-hole between those rims.
                if(inside_size>0 && bay_count>1)
                    for(frame=[1:bay_count-1],hand=[0,1])
                        right(frame*bay_pitch+hand*side_thickness) xscale(hand ? -1 : 1)
                            yrot(90) zrot(90)
                                window_rim_masks(inside_size,inside_round>0 ? "round" : "chamfer");
                if(inside_size>0)
                    for(frame=[0:bay_count])
                        if(!(open_side && frame==0))
                            right(frame*bay_pitch)
                                front_edge_cut(frame==0 ? [1] : frame==bay_count ? [0] : [0,1]);
                if(inside_bevel>0 && junction_radius>0)
                    for(bay=[0:bay_count-1],hand=[0,1],upper=[false,true])
                        if(!(open_side && bay==0 && hand==0))
                            move([bay*bay_pitch+(hand ? width-side_thickness-junction_radius
                                                     : side_thickness+junction_radius),
                                  upper ? height-shelf_thickness-junction_radius
                                        : shelf_thickness+junction_radius,0])
                                xscale(hand ? -1 : 1) yscale(upper ? -1 : 1)
                                    front_junction_cut();
            }
        }
    }

    // Keep original track coordinates relative to the bay, then translate the
    // complete extension. Never recompute tracks from its narrower envelope.
    left(removed_width) difference() {
        union() {
            render(convexity=12) body_structure();
            if(label_position!="none") intersection() {
                // Reuse the body outline to retain the finished shelf corners.
                // The interior rectangle permits the label to rise into the bay.
                union() {
                    // Use the same native prism as the body: a 2D Boolean
                    // would quantize the shared profile and leave tiny slivers.
                    rack_profile_prism(outside,block_width);
                    back(shelf_thickness)
                        cube([block_width,height-2*shelf_thickness,depth]);
                }
                for(bay=[0:bay_count-1]) right(bay*bay_pitch)
                    rack_label_face(label_position,width,height,depth,side_thickness,
                        shelf_thickness,label_face_height,label_width,label_height,
                        label_recess_depth,label_face_thickness,finish_edges,edge_style,
                        edge_size,label_flat_start,
                        [open_side && bay==0 ? 0 : label_join,label_join]);
            }
            if(include_stack_interfaces && rack_variant_has_feet(variant))
                for(bay=[0:bay_count-1]) right(bay*bay_pitch)
                    rack_feet(width,depth,lead_in=foot_lead_in);
            if(has_lips) side_interfaces(removed_width,"lip");
        }
        if(label_position!="none")
            for(bay=[0:bay_count-1]) right(bay*bay_pitch)
                rack_label_recess(label_position,width,height,depth,label_flat_start,
                    label_face_height,label_width,label_height,label_recess_depth);
        if(include_stack_interfaces && rack_variant_has_sockets(variant))
            for(bay=[0:bay_count-1]) right(bay*bay_pitch)
                rack_sockets(width,height,depth,stack_lean);
        if(micro_features!="none" && !preview_fast)
            for(bay=[0:bay_count-1]) right(bay*bay_pitch)
                rack_reinforcement_channels(variant,micro_features,width,height,depth,
                                            stack_lean,level_bottom);
        if(connected) {
            side_interfaces(block_width,"pocket");
            if(side_reinforcement && !preview_fast) {
                side_interfaces(block_width,"pocket_channel");
                if(has_lips) side_interfaces(removed_width,"lip_channel");
            }
        }
    }
}

// Components use print coordinates. The five-degree floor wedge is printed
// with its sloping back on the bed, matching the supplied bottom source.
module filament_rack_print_pose(variant,height=220,stack_lean=5,level_bottom=true) {
    if(rack_variant_has_base(variant) && level_bottom)
        up(height*sin(stack_lean)) xrot(-stack_lean) children();
    else children();
}
