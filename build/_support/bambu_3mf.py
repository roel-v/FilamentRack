"""Create and validate geometry-only multi-plate Bambu Studio project 3MF files."""

from dataclasses import dataclass
from pathlib import Path
import re
import struct
import uuid
import xml.etree.ElementTree as ET
import zipfile


CORE_NAMESPACE = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION_NAMESPACE = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
BAMBU_NAMESPACE = "http://schemas.bambulab.com/package/2021"
RELATIONSHIP_NAMESPACE = "http://schemas.openxmlformats.org/package/2006/relationships"
CONTENT_TYPES_NAMESPACE = "http://schemas.openxmlformats.org/package/2006/content-types"

# Bambu Studio assigns semantic roles through these production-extension UUID
# suffixes. They are not interchangeable with arbitrary RFC 4122 UUIDs: the
# loader uses them to link root objects, external mesh objects, components, and
# build items.
BAMBU_OBJECT_UUID_SUFFIX = "-61cb-4c03-9d28-80fed5dfa1dc"
BAMBU_SUB_OBJECT_UUID_SUFFIX = "-81cb-4c03-9d28-80fed5dfa1dc"
BAMBU_COMPONENT_UUID_SUFFIX = "-b206-40ff-9872-83e8017abed1"
BAMBU_BUILD_UUID = "2c7c17d8-22b5-4d84-8835-1976022ea369"
BAMBU_BUILD_ITEM_UUID_SUFFIX = "-b1ec-4553-aec9-835e5b724bb4"

PLATE_SIZE = 256.0
PLATE_GAP = 51.2
PLATE_COLUMNS = 3
PLATE_PITCH = PLATE_SIZE + PLATE_GAP

ET.register_namespace("", CORE_NAMESPACE)
ET.register_namespace("p", PRODUCTION_NAMESPACE)
ET.register_namespace("BambuStudio", BAMBU_NAMESPACE)


def _qualified(namespace: str, name: str) -> str:
    return f"{{{namespace}}}{name}"


def _number(value: float) -> str:
    return format(value, ".9g")


def _stable_uuid(project_name: str, role: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"makpac-gridfinity:{project_name}:{role}"))


def _bambu_uuid(value: int, suffix: str) -> str:
    return f"{value:08x}{suffix}"


@dataclass(frozen=True)
class Mesh:
    vertices: tuple[tuple[float, float, float], ...]
    triangles: tuple[tuple[int, int, int], ...]

    @property
    def bounds(self) -> tuple[float, float, float, float, float, float]:
        xs = [vertex[0] for vertex in self.vertices]
        ys = [vertex[1] for vertex in self.vertices]
        zs = [vertex[2] for vertex in self.vertices]
        return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def _mesh_from_triangle_vertices(
    triangle_vertices: list[tuple[tuple[float, float, float], ...]],
) -> Mesh:
    vertices: list[tuple[float, float, float]] = []
    vertex_indices: dict[tuple[float, float, float], int] = {}
    triangles: list[tuple[int, int, int]] = []

    for triangle in triangle_vertices:
        indices = []
        for vertex in triangle:
            index = vertex_indices.get(vertex)
            if index is None:
                index = len(vertices)
                vertices.append(vertex)
                vertex_indices[vertex] = index
            indices.append(index)
        triangles.append((indices[0], indices[1], indices[2]))

    if not vertices or not triangles:
        raise ValueError("STL does not contain a nonempty triangle mesh")
    return Mesh(tuple(vertices), tuple(triangles))


def read_stl(path: Path) -> Mesh:
    """Read an ASCII or binary STL without adding a third-party dependency."""
    data = path.read_bytes()
    if len(data) >= 84:
        triangle_count = struct.unpack_from("<I", data, 80)[0]
        if len(data) == 84 + triangle_count * 50:
            triangle_vertices = []
            for triangle_index in range(triangle_count):
                values = struct.unpack_from("<12fH", data, 84 + triangle_index * 50)
                triangle_vertices.append(
                    (
                        (values[3], values[4], values[5]),
                        (values[6], values[7], values[8]),
                        (values[9], values[10], values[11]),
                    )
                )
            return _mesh_from_triangle_vertices(triangle_vertices)

    vertex_pattern = re.compile(
        rb"^\s*vertex\s+([^\s]+)\s+([^\s]+)\s+([^\s]+)\s*$",
        re.MULTILINE,
    )
    raw_vertices = [
        (float(match[1]), float(match[2]), float(match[3]))
        for match in vertex_pattern.finditer(data)
    ]
    if len(raw_vertices) % 3 != 0:
        raise ValueError(f"ASCII STL has an incomplete triangle: {path}")
    return _mesh_from_triangle_vertices(
        [tuple(raw_vertices[index : index + 3]) for index in range(0, len(raw_vertices), 3)]
    )


def _plate_center(index: int) -> tuple[float, float]:
    column = index % PLATE_COLUMNS
    row = index // PLATE_COLUMNS
    return (
        PLATE_SIZE / 2 + column * PLATE_PITCH,
        PLATE_SIZE / 2 - row * PLATE_PITCH,
    )


def _placement(mesh: Mesh, plate_index: int) -> tuple[float, float, float]:
    minimum_x, maximum_x, minimum_y, maximum_y, minimum_z, _ = mesh.bounds
    plate_x, plate_y = _plate_center(plate_index)
    return (
        plate_x - (minimum_x + maximum_x) / 2,
        plate_y - (minimum_y + maximum_y) / 2,
        -minimum_z,
    )


def _transform(translation: tuple[float, float, float]) -> str:
    return "1 0 0 0 1 0 0 0 1 " + " ".join(_number(value) for value in translation)


def _metadata(parent: ET.Element, key: str, value: object) -> ET.Element:
    return ET.SubElement(parent, "metadata", {"key": key, "value": str(value)})


def _xml_bytes(root: ET.Element) -> bytes:
    ET.indent(root, space=" ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _child_model(name: str, object_id: int, backup_id: int, mesh: Mesh) -> bytes:
    model = ET.Element(
        _qualified(CORE_NAMESPACE, "model"),
        {
            "unit": "millimeter",
            "{http://www.w3.org/XML/1998/namespace}lang": "en-US",
            "requiredextensions": "p",
        },
    )
    ET.SubElement(
        model,
        _qualified(CORE_NAMESPACE, "metadata"),
        {"name": "BambuStudio:3mfVersion"},
    ).text = "1"
    resources = ET.SubElement(model, _qualified(CORE_NAMESPACE, "resources"))
    mesh_object = ET.SubElement(
        resources,
        _qualified(CORE_NAMESPACE, "object"),
        {
            "id": str(object_id),
            "type": "model",
            "name": name,
            _qualified(PRODUCTION_NAMESPACE, "UUID"): _bambu_uuid(
                backup_id << 16, BAMBU_SUB_OBJECT_UUID_SUFFIX
            ),
        },
    )
    mesh_element = ET.SubElement(mesh_object, _qualified(CORE_NAMESPACE, "mesh"))
    vertices_element = ET.SubElement(mesh_element, _qualified(CORE_NAMESPACE, "vertices"))
    for x, y, z in mesh.vertices:
        ET.SubElement(
            vertices_element,
            _qualified(CORE_NAMESPACE, "vertex"),
            {"x": _number(x), "y": _number(y), "z": _number(z)},
        )
    triangles_element = ET.SubElement(mesh_element, _qualified(CORE_NAMESPACE, "triangles"))
    for first, second, third in mesh.triangles:
        ET.SubElement(
            triangles_element,
            _qualified(CORE_NAMESPACE, "triangle"),
            {"v1": str(first), "v2": str(second), "v3": str(third)},
        )
    ET.SubElement(model, _qualified(CORE_NAMESPACE, "build"))
    return _xml_bytes(model)


def _root_model(
    project_name: str,
    parts: list[tuple[str, int, int, tuple[float, float, float]]],
) -> bytes:
    model = ET.Element(
        _qualified(CORE_NAMESPACE, "model"),
        {
            "unit": "millimeter",
            "{http://www.w3.org/XML/1998/namespace}lang": "en-US",
            "requiredextensions": "p",
        },
    )
    for key, value in (
        ("Application", "makpac-gridfinity Python builder"),
        ("BambuStudio:3mfVersion", "1"),
        ("Title", project_name),
    ):
        ET.SubElement(
            model,
            _qualified(CORE_NAMESPACE, "metadata"),
            {"name": key},
        ).text = value

    resources = ET.SubElement(model, _qualified(CORE_NAMESPACE, "resources"))
    for part_index, (name, mesh_id, assembly_id, _) in enumerate(parts, start=1):
        assembly = ET.SubElement(
            resources,
            _qualified(CORE_NAMESPACE, "object"),
            {
                "id": str(assembly_id),
                "type": "model",
                "name": name,
                _qualified(PRODUCTION_NAMESPACE, "UUID"): _bambu_uuid(
                    part_index, BAMBU_OBJECT_UUID_SUFFIX
                ),
            },
        )
        components = ET.SubElement(assembly, _qualified(CORE_NAMESPACE, "components"))
        ET.SubElement(
            components,
            _qualified(CORE_NAMESPACE, "component"),
            {
                "objectid": str(mesh_id),
                _qualified(PRODUCTION_NAMESPACE, "path"): f"/3D/Objects/object_{mesh_id}.model",
                _qualified(PRODUCTION_NAMESPACE, "UUID"): _bambu_uuid(
                    part_index << 16, BAMBU_COMPONENT_UUID_SUFFIX
                ),
                "transform": "1 0 0 0 1 0 0 0 1 0 0 0",
            },
        )

    build = ET.SubElement(
        model,
        _qualified(CORE_NAMESPACE, "build"),
        {_qualified(PRODUCTION_NAMESPACE, "UUID"): BAMBU_BUILD_UUID},
    )
    for _, _, assembly_id, translation in parts:
        ET.SubElement(
            build,
            _qualified(CORE_NAMESPACE, "item"),
            {
                "objectid": str(assembly_id),
                _qualified(PRODUCTION_NAMESPACE, "UUID"): _bambu_uuid(
                    assembly_id, BAMBU_BUILD_ITEM_UUID_SUFFIX
                ),
                "transform": _transform(translation),
                "printable": "1",
            },
        )
    return _xml_bytes(model)


def _model_settings(
    project_name: str,
    parts: list[tuple[str, int, int, tuple[float, float, float], Mesh]],
) -> bytes:
    config = ET.Element("config")
    for name, mesh_id, assembly_id, _, mesh in parts:
        object_element = ET.SubElement(config, "object", {"id": str(assembly_id)})
        _metadata(object_element, "name", name)
        _metadata(object_element, "extruder", 1)
        ET.SubElement(object_element, "metadata", {"face_count": str(len(mesh.triangles))})
        part = ET.SubElement(
            object_element,
            "part",
            {
                "id": str(mesh_id),
                "subtype": "normal_part",
                "uuid": _stable_uuid(project_name, f"part:{name}"),
            },
        )
        _metadata(part, "name", name)
        _metadata(part, "matrix", "1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1")
        _metadata(part, "source_file", f"{name}.stl")
        _metadata(part, "source_object_id", 0)
        _metadata(part, "source_volume_id", 0)
        _metadata(part, "source_offset_x", 0)
        _metadata(part, "source_offset_y", 0)
        _metadata(part, "source_offset_z", 0)
        ET.SubElement(
            part,
            "mesh_stat",
            {
                "face_count": str(len(mesh.triangles)),
                "edges_fixed": "0",
                "degenerate_facets": "0",
                "facets_removed": "0",
                "facets_reversed": "0",
                "backwards_edges": "0",
            },
        )

    for plate_index, (name, _, assembly_id, _, _) in enumerate(parts):
        plate = ET.SubElement(config, "plate")
        _metadata(plate, "plater_id", plate_index + 1)
        _metadata(plate, "plater_name", name)
        _metadata(plate, "locked", "false")
        instance = ET.SubElement(plate, "model_instance")
        _metadata(instance, "object_id", assembly_id)
        _metadata(instance, "instance_id", 0)
        _metadata(instance, "identify_id", 100 + plate_index)

    assemble = ET.SubElement(config, "assemble")
    for _, _, assembly_id, translation, _ in parts:
        ET.SubElement(
            assemble,
            "assemble_item",
            {
                "object_id": str(assembly_id),
                "instance_id": "0",
                "transform": _transform(translation),
                "offset": "0 0 0",
            },
        )
    return _xml_bytes(config)


def _relationships(targets: list[str]) -> bytes:
    # Bambu's loader compares these tag names literally without XML namespace
    # expansion, so the namespace must be the default rather than a prefix.
    relationships = ET.Element("Relationships", {"xmlns": RELATIONSHIP_NAMESPACE})
    for index, target in enumerate(targets, start=1):
        ET.SubElement(
            relationships,
            "Relationship",
            {
                "Target": target,
                "Id": f"rel-{index}",
                "Type": "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel",
            },
        )
    return _xml_bytes(relationships)


def _content_types() -> bytes:
    types = ET.Element("Types", {"xmlns": CONTENT_TYPES_NAMESPACE})
    for extension, content_type in (
        ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
        ("model", "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"),
        ("config", "application/octet-stream"),
    ):
        ET.SubElement(
            types,
            "Default",
            {"Extension": extension, "ContentType": content_type},
        )
    return _xml_bytes(types)


def build_bambu_project(
    output_path: Path,
    project_name: str,
    stl_parts: list[tuple[str, Path]],
) -> None:
    """Package ordered STL parts as one centred-part-per-plate Bambu project."""
    if not stl_parts:
        raise ValueError("A Bambu project requires at least one STL part")
    names = [name for name, _ in stl_parts]
    if len(set(names)) != len(names):
        raise ValueError("Bambu project part names must be unique")

    meshes = [(name, path, read_stl(path)) for name, path in stl_parts]
    packaged_parts = []
    settings_parts = []
    for index, (name, _, mesh) in enumerate(meshes):
        mesh_id = index * 2 + 1
        assembly_id = index * 2 + 2
        translation = _placement(mesh, index)
        packaged_parts.append((name, mesh_id, assembly_id, translation))
        settings_parts.append((name, mesh_id, assembly_id, translation, mesh))

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED) as package:
        package.writestr("[Content_Types].xml", _content_types())
        package.writestr("_rels/.rels", _relationships(["/3D/3dmodel.model"]))
        package.writestr("3D/3dmodel.model", _root_model(project_name, packaged_parts))
        child_targets = []
        for backup_id, ((name, _, mesh), (_, mesh_id, _, _)) in enumerate(
            zip(meshes, packaged_parts, strict=True),
            start=1,
        ):
            child_path = f"3D/Objects/object_{mesh_id}.model"
            child_targets.append(f"/{child_path}")
            package.writestr(child_path, _child_model(name, mesh_id, backup_id, mesh))
        package.writestr("3D/_rels/3dmodel.model.rels", _relationships(child_targets))
        package.writestr(
            "Metadata/model_settings.config",
            _model_settings(project_name, settings_parts),
        )
        package.writestr("Metadata/project_settings.config", b"{}\n")
        package.writestr(
            "Metadata/slice_info.config",
            b'<?xml version="1.0" encoding="UTF-8"?><config/>\n',
        )

    validate_bambu_project(output_path, settings_parts)


def validate_bambu_project(
    path: Path,
    expected_parts: list[tuple[str, int, int, tuple[float, float, float], Mesh]],
) -> None:
    """Validate package structure, relationships, plate assignment, and placement."""
    with zipfile.ZipFile(path, "r") as package:
        members = set(package.namelist())
        required = {
            "[Content_Types].xml",
            "_rels/.rels",
            "3D/3dmodel.model",
            "3D/_rels/3dmodel.model.rels",
            "Metadata/model_settings.config",
        }
        missing = required - members
        if missing:
            raise ValueError(f"Bambu project is missing package members: {sorted(missing)}")

        for member in members:
            if member.endswith((".xml", ".model")) or member in {
                "Metadata/model_settings.config",
                "Metadata/slice_info.config",
            }:
                ET.fromstring(package.read(member))

        root_model = ET.fromstring(package.read("3D/3dmodel.model"))
        core = {"c": CORE_NAMESPACE}
        objects = root_model.findall("c:resources/c:object", core)
        build_items = root_model.findall("c:build/c:item", core)
        if len(objects) != len(expected_parts) or len(build_items) != len(expected_parts):
            raise ValueError("3MF object/build count does not match the requested parts")
        build = root_model.find("c:build", core)
        if (
            build is None
            or build.attrib.get(_qualified(PRODUCTION_NAMESPACE, "UUID")) != BAMBU_BUILD_UUID
        ):
            raise ValueError("3MF build does not use Bambu Studio's required UUID")

        settings = ET.fromstring(package.read("Metadata/model_settings.config"))
        plates = settings.findall("plate")
        setting_objects = settings.findall("object")
        if len(plates) != len(expected_parts) or len(setting_objects) != len(expected_parts):
            raise ValueError("Bambu object/plate count does not match the requested parts")

        setting_names = [
            next(
                metadata.attrib["value"]
                for metadata in object_element.findall("metadata")
                if metadata.attrib.get("key") == "name"
            )
            for object_element in setting_objects
        ]
        if len(set(setting_names)) != len(expected_parts):
            raise ValueError("Bambu project object names are not unique")
        expected_names = [part[0] for part in expected_parts]
        if setting_names != expected_names:
            raise ValueError("Bambu project object names or order changed while packaging")

        for relationship_member in ("_rels/.rels", "3D/_rels/3dmodel.model.rels"):
            relationship_xml = package.read(relationship_member)
            if b"<rel:" in relationship_xml:
                raise ValueError(
                    f"{relationship_member} uses a namespace prefix Bambu Studio cannot parse"
                )
            relationships = ET.fromstring(relationship_xml)
            for relationship in relationships:
                target = relationship.attrib["Target"].lstrip("/")
                if target not in members:
                    raise ValueError(
                        f"Relationship in {relationship_member} has no package target: {target}"
                    )

        for plate_index, (plate, expected) in enumerate(zip(plates, expected_parts, strict=True)):
            name, mesh_id, assembly_id, translation, mesh = expected
            backup_id = plate_index + 1
            root_object = objects[plate_index]
            if root_object.attrib.get(_qualified(PRODUCTION_NAMESPACE, "UUID")) != _bambu_uuid(
                backup_id, BAMBU_OBJECT_UUID_SUFFIX
            ):
                raise ValueError(f"Root object {plate_index + 1} has an incompatible Bambu UUID")
            components = root_object.findall("c:components/c:component", core)
            if len(components) != 1:
                raise ValueError(f"Root object {plate_index + 1} does not contain one component")
            component = components[0]
            if component.attrib.get("objectid") != str(mesh_id):
                raise ValueError(f"Root object {plate_index + 1} references the wrong mesh object")
            if component.attrib.get(_qualified(PRODUCTION_NAMESPACE, "path")) != (
                f"/3D/Objects/object_{mesh_id}.model"
            ):
                raise ValueError(f"Root object {plate_index + 1} references the wrong mesh path")
            if component.attrib.get(_qualified(PRODUCTION_NAMESPACE, "UUID")) != _bambu_uuid(
                backup_id << 16, BAMBU_COMPONENT_UUID_SUFFIX
            ):
                raise ValueError(f"Component {plate_index + 1} has an incompatible Bambu UUID")
            build_item = build_items[plate_index]
            if build_item.attrib.get("objectid") != str(assembly_id):
                raise ValueError(f"Build item {plate_index + 1} references the wrong object")
            if build_item.attrib.get(_qualified(PRODUCTION_NAMESPACE, "UUID")) != _bambu_uuid(
                assembly_id, BAMBU_BUILD_ITEM_UUID_SUFFIX
            ):
                raise ValueError(f"Build item {plate_index + 1} has an incompatible Bambu UUID")
            packaged_transform = tuple(
                float(value) for value in build_item.attrib["transform"].split()[-3:]
            )
            if any(
                abs(actual - wanted) > 1e-6
                for actual, wanted in zip(packaged_transform, translation, strict=True)
            ):
                raise ValueError(f"Build transform changed while packaging {name}")

            instances = plate.findall("model_instance")
            if len(instances) != 1:
                raise ValueError(f"Plate {plate_index + 1} does not contain exactly one instance")
            plate_metadata = {
                metadata.attrib["key"]: metadata.attrib["value"]
                for metadata in plate.findall("metadata")
            }
            if plate_metadata.get("plater_id") != str(plate_index + 1):
                raise ValueError(f"Plate {plate_index + 1} has the wrong plate ID")
            if plate_metadata.get("plater_name") != name:
                raise ValueError(f"Plate {plate_index + 1} has the wrong name")
            object_ids = {
                metadata.attrib["value"]
                for metadata in instances[0].findall("metadata")
                if metadata.attrib.get("key") == "object_id"
            }
            if object_ids != {str(assembly_id)}:
                raise ValueError(f"Plate {plate_index + 1} references the wrong object")

            child_path = f"3D/Objects/object_{mesh_id}.model"
            if child_path not in members:
                raise ValueError(f"Missing mesh object part: {child_path}")
            child = ET.fromstring(package.read(child_path))
            child_object = child.find("c:resources/c:object", core)
            if child_object is None or child_object.attrib.get(
                _qualified(PRODUCTION_NAMESPACE, "UUID")
            ) != _bambu_uuid(backup_id << 16, BAMBU_SUB_OBJECT_UUID_SUFFIX):
                raise ValueError(f"Mesh object {plate_index + 1} has an incompatible Bambu UUID")
            triangles = child.findall("c:resources/c:object/c:mesh/c:triangles/c:triangle", core)
            if len(triangles) != len(mesh.triangles):
                raise ValueError(f"Mesh triangle count changed while packaging {name}")

            minimum_x, maximum_x, minimum_y, maximum_y, minimum_z, _ = mesh.bounds
            plate_x, plate_y = _plate_center(plate_index)
            translated_center_x = (minimum_x + maximum_x) / 2 + translation[0]
            translated_center_y = (minimum_y + maximum_y) / 2 + translation[1]
            translated_minimum_z = minimum_z + translation[2]
            if any(
                abs(value) > 1e-6
                for value in (
                    translated_center_x - plate_x,
                    translated_center_y - plate_y,
                    translated_minimum_z,
                )
            ):
                raise ValueError(f"Part {name} is not centred on and resting on its plate")
