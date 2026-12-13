// Visibility only: these predicates never change geometry or stored parameter values.
function rack_ui_rack(output) =
    output=="filament_rack_body" || output=="filament_rack_inside_round" ||
    output=="filament_rack_top" || output=="filament_rack_middle" ||
    output=="filament_rack_bottom" || output=="filament_rack_single";
function rack_ui_body(output) = rack_ui_rack(output) ||
    output=="filament_rack_shared_row" || output=="filament_rack_assembly";
function rack_ui_variant(output) = output=="filament_rack_body" ||
    output=="filament_rack_inside_round" || output=="filament_rack_shared_row";
function rack_ui_role(output,variant) =
    output=="filament_rack_top" ? "top" :
    output=="filament_rack_middle" ? "middle" :
    output=="filament_rack_bottom" ? "bottom" :
    output=="filament_rack_single" ? "single" : variant;
function rack_ui_roof(output,variant) = rack_ui_body(output) &&
    (rack_ui_role(output,variant)=="top" || rack_ui_role(output,variant)=="single");
function rack_ui_feet(output,variant) = output=="filament_rack_assembly" ||
    (rack_ui_body(output) && (rack_ui_role(output,variant)=="middle" || rack_ui_role(output,variant)=="top"));
function rack_ui_base(output,variant) = output=="filament_rack_assembly" ||
    (rack_ui_body(output) && (rack_ui_role(output,variant)=="bottom" || rack_ui_role(output,variant)=="single"));
function rack_ui_connected(output,layout) = output=="filament_rack_shared_row" ||
    (rack_ui_rack(output) && layout!="standalone");
function rack_ui_joint(output) = output=="filament_rack_joint_lip_test" ||
    output=="filament_rack_joint_socket_test" || output=="filament_rack_joint_pair_test" ||
    output=="filament_rack_joint_fit_view";
