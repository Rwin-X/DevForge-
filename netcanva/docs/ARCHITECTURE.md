# NetCanvas architecture

## Layers
- `core/`: pure Python, no Qt.
- `ui/`: PyQt6. `Document` owns a `Topology` and a `QUndoStack`. Every edit is one `Change` command that
  swaps whole objects, so undo works the same for every action. The scene mirrors the topology.
- `data/`: lessons, templates and glossary as JSON.

| Module | Responsibility |
|---|---|
| core/models, topology, catalog | Data classes, connection rules, device and cable types |
| core/fields, net | Parsing and explaining every setting (used by UI, loader and builder) |
| core/l2, engine, console | Spanning tree, forwarding, packet simulation, device commands |
| core/analysis, report | Findings, statistics, HTML and CSV |
| core/lessons, builder | Lesson loading and checking, compact network descriptions |
| core/project, recovery | Versioned file format and autosave |

## Data model
    Topology  devices, links, shapes, layers
    Device    id, kind, name, x, y, z, locked, group, config
    Config    interfaces {name: Iface}, gateway, dns, routes, acls, pools, records, ...
    Link      id, kind, a, b (device and port), bandwidth_mbps, delay_ms, length_m, up
    Shape     id, kind, points, color, fill, width, text, zone, z, locked, group

Interface names are physical ports, router subinterfaces (`Gi0/0.10`) or switch VLAN interfaces (`Vlan10`).

## Simulation
`Sim.run` returns a list of events. Each event holds the headers on the wire, the fields that changed and
the table rows that were added, so stepping backward only moves an index.
