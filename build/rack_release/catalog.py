"""Expand the existing manufacturing and presentation declarations once."""
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Item:
    original: object
    specification: object

    @property
    def role(self):
        return self.original.role

    @property
    def reinforcement(self):
        return self.original.reinforcement

    def metadata(self):
        return self.original.metadata()


def expand(definition, preset, maker, estimator, guide):
    selection = definition["presets"][preset]
    if definition['nominal_label_defaults']['label_position'] != 'none':
        raise ValueError('Labeled prebuilds need new explicit artifact identities; label-free IDs cannot be repurposed')

    def frozen(spec):
        params = dict(definition["nominal_label_defaults"])
        params.update(dict(spec.parameters))
        return replace(spec, parameters=tuple(params.items()))

    def matches(item):
        return (item.orientation in selection["orientations"] and item.style in selection["styles"]
                and item.bays in selection["bays"])

    kits = tuple(k for k in maker.KITS if k.reinforcement == "m1" and matches(k)
                 and k.assembly in selection["assemblies"])
    members = {name for kit in kits for name in kit.build_set.members}
    layouts = {layout for name in selection["assemblies"] for layout in maker.ASSEMBLIES[name]}
    estimates = [Item(item, frozen(item.specification)) for item in maker.PREBUILDS
                 if matches(item) and item.layout in layouts and item.reinforcement in ("m1", "plain")]
    if selection["label_examples"]:
        estimates += [Item(item, frozen(item.specification)) for item in estimator.estimate_items()
                      if hasattr(item, "example")]
    meshes = {item.specification.name: item.specification for item in estimates}
    meshes[maker.CLIP.name] = frozen(maker.CLIP)
    images = [frozen(spec) for kit, spec in zip(guide.KIT_SELECTION, guide.KIT_IMAGES)
              if kit in kits]
    images += [frozen(spec) for spec in guide.ROLE_IMAGES + guide.EDGE_IMAGES + guide.MICRO_IMAGES]
    if selection["label_examples"]:
        images += [frozen(spec) for spec in guide.LABEL_IMAGES + guide.LABEL_DETAILS]
    if not kits or not members <= meshes.keys():
        raise ValueError("Release selection has incomplete kit membership")
    return {"kits": kits, "distributed": sorted(members), "estimates": estimates,
            "meshes": meshes, "images": images}
