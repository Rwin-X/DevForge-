from PyQt6.QtCore import QPointF, Qt
import pytest

from netcanvas.core.project import to_dict
from netcanvas.ui import tool_dialogs
from netcanvas.ui.main_window import MODES, MainWindow

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture
def window(qtbot, tmp_path):
    window = MainWindow(tmp_path / "data")
    qtbot.addWidget(window)
    window._may_discard = lambda: True
    window.show()
    qtbot.waitExposed(window)
    return window


def at(window, x, y):
    return window.view.mapFromScene(QPointF(x, y))


def click(qtbot, window, x, y):
    qtbot.mouseClick(window.view.viewport(), LEFT, pos=at(window, x, y))


def drag(qtbot, window, start, end):
    port = window.view.viewport()
    qtbot.mousePress(port, LEFT, pos=at(window, *start))
    qtbot.mouseMove(port, at(window, *end))
    qtbot.mouseRelease(port, LEFT, pos=at(window, *end))


def test_stamp_cable_move_delete_and_undo(qtbot, window):
    view, document = window.view, window.document
    window.use_stamp("pc")
    click(qtbot, window, -96, 0)
    window.use_stamp("l2switch")
    click(qtbot, window, 96, 0)
    view.choose_port = lambda device_id, media: document.topology.free_ports(device_id, media)[0]
    window.use_tool("cable")
    click(qtbot, window, -96, 0)
    click(qtbot, window, 96, 0)
    assert [l.kind for l in document.topology.links.values()] == ["straight"]
    pc = next(i for i in view.canvas.items_by_id.values() if i.collection == "devices")
    pc.setPos(-100, 50)
    view.commit_moves()
    assert (pc.pos().x(), pc.pos().y()) == (-96, 48)
    view.canvas.select([pc.model.id])
    window.delete_selection()
    assert len(document.topology.devices) == 1 and not document.topology.links
    final = to_dict(document.topology)
    while document.stack.canUndo():
        document.stack.undo()
    assert not document.topology.devices and not view.canvas.items_by_id
    while document.stack.canRedo():
        document.stack.redo()
    assert to_dict(document.topology) == final


@pytest.mark.parametrize("tool", ["pen", "line", "arrow", "rect", "ellipse", "zone"])
def test_drawing_tools(qtbot, window, tool):
    window.use_tool(tool)
    drag(qtbot, window, (-96, -96), (96, 48))
    shape, = window.document.topology.shapes.values()
    assert shape.kind == tool and len(shape.points) >= 2
    window.view.viewport().repaint()


def test_text_note_erase_and_layers(qtbot, window):
    window.view.ask_text = lambda title: "hello"
    window.use_tool("note")
    click(qtbot, window, 0, 0)
    window.use_tool("text")
    click(qtbot, window, 0, 120)
    assert [s.kind for s in window.document.topology.shapes.values()] == ["note", "text"]
    window.use_tool("eraser")
    click(qtbot, window, 20, 10)
    assert len(window.document.topology.shapes) == 1
    window.document.update("layers", "annotations", "visible", False)
    assert not any(i.isVisible() for i in window.view.canvas.items_by_id.values())
    window.document.stack.undo()
    assert all(i.isVisible() for i in window.view.canvas.items_by_id.values())


def test_copy_group_align_lock_and_order(window):
    d = window.document
    for x in (0, 100, 300):
        d.add_device("pc", x, x / 2)
    window.select_all()
    window.align("top")
    assert {v.y for v in d.topology.devices.values()} == {0}
    window.select_all()
    window.distribute("x")
    assert sorted(v.x for v in d.topology.devices.values()) == [0, 150, 300]
    window.select_all()
    window.group()
    first = next(iter(d.topology.devices))
    window.view.canvas.select([first])
    assert len(window.view.canvas.selected("devices")) == 3
    window.duplicate()
    assert len(d.topology.devices) == 6 and len({v.name for v in d.topology.devices.values()}) == 6
    window.select_all()
    window.set_locked(True)
    window.delete_selection()
    window.nudge(1, 0)
    assert len(d.topology.devices) == 6 and min(v.x for v in d.topology.devices.values()) == 0
    window.unlock_all()
    window.restack(True)
    window.ungroup()
    assert not any(v.locked or v.group for v in d.topology.devices.values())


def test_every_template_renders_and_every_object_has_an_inspector(window):
    for name in window.templates:
        window.load_template(name)
        topology = window.document.topology
        for key in [*topology.devices, *topology.links]:
            window.view.canvas.select([key])
            assert window.inspector.editors
        window.view.viewport().repaint()


def test_inspector_validates_as_you_type(qtbot, window):
    window.load_template("Small office")
    pc = window.document.topology.find("PC1")
    window.view.canvas.select([pc.id])
    editor = window.inspector.editors["ip"]
    editor.selectAll()
    qtbot.keyClicks(editor, "999")
    assert window.document.topology.devices[pc.id].config.interfaces["Eth0"].ip == "10.10.10.11/24"
    editor.selectAll()
    qtbot.keyClicks(editor, "10.10.10.50/24")
    assert window.document.topology.devices[pc.id].config.interfaces["Eth0"].ip == "10.10.10.50/24"
    name = window.inspector.editors["name"]
    name.selectAll()
    qtbot.keyClicks(name, "Desk")
    assert window.document.topology.devices[pc.id].name == "Desk"
    window.document.stack.undo()
    assert window.document.topology.devices[pc.id].name == "PC1"


def test_new_subinterface_from_inspector(qtbot, window):
    window.load_template("Router-on-a-stick")
    router = window.document.topology.find("R1")
    window.view.canvas.select([router.id])
    field = window.inspector.editors["new_interface"]
    field.setText("Gi0/0.30")
    field.returnPressed.emit()
    assert "Gi0/0.30" in window.document.topology.devices[router.id].config.interfaces


def test_simulate_step_tables_and_console(qtbot, window):
    window.load_template("Router-on-a-stick")
    source = window.document.topology.find("PC1").id
    window.set_mode(1)
    window.run_action("ping", source, "PC2")
    qtbot.waitUntil(lambda: window.simulate.result is not None)
    assert window.simulate.result.ok
    for _ in range(6):
        window.simulate.step(1)
    window.simulate.step(-1)
    events = window.simulate.result.events
    window.simulate.show_step(next(i for i, e in enumerate(events) if e.kind == "tx"))
    assert window.simulate.tree.topLevelItemCount() and window.view.packet is not None
    window.bottom.table_device.setCurrentText("SW1")
    window.bottom.table_kind.setCurrentText("MAC address")
    window.simulate.show_step(len(window.simulate.result.events) - 1)
    assert window.bottom.table.rowCount() >= 2
    window.simulate.speed.setValue(10)
    window.simulate.index = -1
    window.simulate.toggle_play()
    qtbot.waitUntil(lambda: not window.simulate.playing, timeout=20000)
    window.run_command(source, "arp -a")
    qtbot.waitUntil(lambda: "192.168.10.1" in window.bottom.output.toPlainText())
    window.document.add_device("pc", 500, 500)
    assert window.simulate.result is None and not window.sim_tables


def test_analysis_and_finding_highlight(qtbot, window):
    window.document.add_device("pc", 0, 0)
    window.run_analysis()
    qtbot.waitUntil(lambda: window.report is not None)
    assert window.bottom.findings.count() == 1
    window.bottom.findings.setCurrentRow(0)
    assert window.view.canvas.selected("devices") and "Why it matters" in window.analyze_panel.detail.text()
    window._open_finding_lesson()
    assert window.stack.currentIndex() == MODES.index("Learn")


def test_lesson_load_check_hint_progress(window):
    window.learn.select("l01")
    window.learn.load()
    window.learn.check()
    assert "FAIL" in window.learn.feedback.text()
    window.learn.hint()
    assert "Hint 1" in window.learn.feedback.text()
    window.document.update("devices", "d-PC2", "config",
                           window.document.topology.devices["d-PC1"].config)
    pc = window.view.canvas
    pc.select(["d-PC2"])
    editor = window.inspector.editors["ip"]
    editor.setText("192.168.1.20/24")
    editor.textEdited.emit(editor.text())
    window.learn.check()
    assert "Task complete" in window.learn.feedback.text() and "l01" in window.progress.done


@pytest.mark.parametrize("kind", ["png", "svg", "pdf", "html", "csv"])
def test_exports(qtbot, window, tmp_path, kind):
    window.load_template("Home LAN")
    path = tmp_path / f"out.{kind}"
    window.export(kind, path)
    qtbot.waitUntil(lambda: path.exists() and path.stat().st_size > 100, timeout=20000)


def test_save_load_autosave_and_recovery(qtbot, window, tmp_path):
    window.document.add_device("router", 0, 0)
    window.autosave()
    qtbot.waitUntil(window.recovery.path.exists)
    path = tmp_path / "n.netcanvas.json"
    window.save_to(path)
    qtbot.waitUntil(lambda: not window._busy)
    assert window.document.stack.isClean() and not window.recovery.path.exists()
    window.new_project()
    window.load_path(path)
    qtbot.waitUntil(lambda: not window._busy)
    assert len(window.view.canvas.items_by_id) == 1
    window.load_path(tmp_path / "missing.json")
    qtbot.waitUntil(lambda: not window._busy)
    window.save_to(tmp_path / "no_dir" / "x.json")
    qtbot.waitUntil(lambda: not window._busy)
    assert not window.document.stack.isClean()


def test_dialogs_shortcuts_and_views(window):
    window.document.add_device("pc", 0, 0)
    window.document.add_device("pc", 96, 0)
    assert "Usable hosts       62" in tool_dialogs.subnet_dialog(window).output.toPlainText()
    assert "sales" in tool_dialogs.vlsm_dialog(window).output.toPlainText()
    assert "11000000" in tool_dialogs.convert_dialog(window).output.toPlainText()
    assert "no working" in tool_dialogs.path_dialog(window, window.document.topology).output.toPlainText()
    assert "Ctrl+Z" in tool_dialogs.list_dialog(window, "Keys", {"Ctrl+Z": "Undo"}).output.toPlainText()
    keys = [k for k, _, _ in window.shortcut_table()]
    assert len(keys) == len(set(keys))
    for name in ("show_grid", "show_rulers", "snap"):
        window.toggle_view(name)
    window.toggle_minimap()
    window.toggle_bottom()
    window.view.fit()
    window.view.viewport().repaint()


def test_real_mouse_drag_moves_devices_and_drawings(qtbot, window):
    window.document.add_device("pc", 0, 0)
    window.use_tool("rect")
    drag(qtbot, window, (96, 96), (192, 144))
    window.use_tool("select")
    drag(qtbot, window, (0, 0), (48, 72))
    device, = window.document.topology.devices.values()
    assert (device.x, device.y) == (48, 72)
    drag(qtbot, window, (96, 120), (144, 120))
    shape, = window.document.topology.shapes.values()
    assert shape.points[0] == [144, 96]


def test_loading_another_project_rebinds_cables(window):
    names = list(window.templates)
    for name in [*names, *reversed(names)]:
        window.load_template(name)
        items = window.view.canvas.items_by_id
        for key, link in window.document.topology.links.items():
            assert items[key].a is items[link.a.device_id] and items[key].b is items[link.b.device_id]
        assert len(items) == len(window.document.topology.devices) + len(window.document.topology.links)
