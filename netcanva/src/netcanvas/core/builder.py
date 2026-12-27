"""Compact, readable network descriptions used by templates, lessons and tests."""
from .fields import DEVICE_FIELDS, IFACE_FIELDS, check_interface_name
from .models import Device, Endpoint, Iface, Shape
from .topology import Topology


def build(spec: dict) -> Topology:
    """Ids are derived from names, so a built network behaves identically every time."""
    topology = Topology()
    for name, kind, x, y in spec.get("devices", []):
        topology.add_device(Device(f"d-{name}", kind, name, float(x), float(y)))
    for i, (a, b, *cable) in enumerate(spec.get("links", [])):
        ends = [Endpoint(f"d-{n}", p) for n, p in (a.split(":"), b.split(":"))]
        link = topology.create_link(*ends, cable[0] if cable else None)
        link.id = f"l-{i}"
        topology.add_link(link)
    for name, settings in spec.get("config", {}).items():
        configure(topology.devices[f"d-{name}"], settings)
    for i, raw in enumerate(spec.get("shapes", [])):
        shape = Shape(f"s-{i}", **raw)
        topology.put("shapes", shape.id, shape)
    return topology


def configure(device: Device, settings: dict) -> None:
    for key, value in settings.items():
        if key == "if":
            for name, values in value.items():
                check_interface_name(device.kind, name)
                iface = device.config.interfaces.setdefault(name, Iface())
                for attr, raw in values.items():
                    setattr(iface, attr, IFACE_FIELDS[attr].parse(str(raw)))
        else:
            setattr(device.config, key, DEVICE_FIELDS[key].parse(str(value)))
