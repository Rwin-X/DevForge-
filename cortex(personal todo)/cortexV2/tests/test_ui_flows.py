"""End-to-end UI flows under the offscreen platform."""
from datetime import date, timedelta

import pytest
from PyQt6.QtCore import Qt

from cortex.core.models import Task
from cortex.core.storage import Storage
from cortex.ui.context import Context
from cortex.ui.main_window import MainWindow
from cortex.ui.quick_switcher import QuickSwitcher
from cortex.ui.settings import Settings

TODAY = date(2026, 12, 9)  # Wednesday


@pytest.fixture()
def win(qtbot, tmp_path):
    ctx = Context(Storage(":memory:"), Settings("cortex-test", path=tmp_path / "s.ini"), today=TODAY)
    w = MainWindow(ctx, str(tmp_path / "x.db"))
    qtbot.addWidget(w)
    w.show()
    return w


def test_quick_capture_creates_parsed_task(win, qtbot):
    dash = win.views["dashboard"]
    dash.capture.setText("Write report !high #work @Atlas ^fri ~1h30m")
    qtbot.keyClick(dash.capture, Qt.Key.Key_Return)
    (t,) = win.ctx.storage.list_tasks()
    assert (t.title, t.priority, t.project, t.estimate_min) == ("Write report", 3, "Atlas", 90)
    assert t.due == date(2026, 12, 11) and t.tags == ["work"]
    assert dash.capture.text() == ""


def test_completing_from_dashboard_updates_stats(win):
    db = win.ctx.storage
    t = db.add_task(Task(title="Plan", due=TODAY, estimate_min=30))
    win.ctx.bus.tasks_changed.emit()
    dash = win.views["dashboard"]
    row = dash.plan_rows.itemAt(0).widget()
    row.check.click()
    assert db.get_task(t.id).done


def test_tasks_table_filter_search_and_toggle(win, qtbot):
    db = win.ctx.storage
    db.add_task(Task(title="Alpha", due=TODAY))
    db.add_task(Task(title="Beta", due=TODAY + timedelta(days=3)))
    db.add_task(Task(title="Late", due=TODAY - timedelta(days=2)))
    tv = win.views["tasks"]
    win.ctx.bus.tasks_changed.emit()
    assert tv.table.rowCount() == 3
    tv.filter.setCurrentIndex(tv.filter.findData("overdue"))
    assert tv.table.rowCount() == 1 and tv.table.item(0, 1).text() == "Late"
    tv.filter.setCurrentIndex(tv.filter.findData("open"))
    tv.search.setText("alp")
    assert tv.table.rowCount() == 1
    tv._on_cell_clicked(0, 0)  # the check column completes the task
    assert db.list_tasks(include_done=False, query="alp") == []


def test_board_drop_changes_status_and_recurrence_spawns(win, qtbot):
    db = win.ctx.storage
    t = db.add_task(Task(title="Water", due=TODAY, recurrence="daily"))
    tv = win.views["tasks"]
    tv.board_btn.click()
    tv._on_board_drop([t.id], "done")
    qtbot.waitUntil(lambda: db.get_task(t.id).status == "done", timeout=2000)
    assert len([x for x in db.list_tasks(include_done=False)]) == 1  # the next occurrence


def test_planner_drop_reschedules_and_backlog_unschedules(win, qtbot):
    db = win.ctx.storage
    t = db.add_task(Task(title="Move me"))
    pv = win.views["planner"]
    pv.refresh()
    target = pv.days[4].list.target
    pv._on_drop([t.id], target)
    qtbot.waitUntil(lambda: db.get_task(t.id).due == target, timeout=2000)
    pv._on_drop([t.id], None)
    qtbot.waitUntil(lambda: db.get_task(t.id).due is None, timeout=2000)


def test_auto_plan_schedules_unscheduled_tasks(win):
    db = win.ctx.storage
    for i in range(3):
        db.add_task(Task(title=f"t{i}", priority=2, estimate_min=60))
    win.views["planner"]._auto_plan()
    assert all(t.due == TODAY for t in db.list_tasks())


def test_notes_autosave_links_and_backlinks(win, qtbot):
    nv = win.notes
    db = win.ctx.storage
    a = db.add_note("Alpha", "")
    win.ctx.bus.notes_changed.emit()
    nv.open_note(a.id)
    nv.editor.setPlainText("See [[Beta]] #idea")
    qtbot.waitUntil(lambda: db.get_note(a.id).body.startswith("See"), timeout=3000)
    assert db.get_note(a.id).tags == ["idea"]
    nv.open_title("Beta")  # missing note is created
    beta = db.note_by_title("Beta")
    assert beta is not None and nv.current_id == beta.id
    assert [n.title for n in db.backlinks(beta.id)] == ["Alpha"]
    assert nv.backlinks.item(0).text() == "Alpha"


def test_note_rename_updates_links_in_other_notes(win):
    db = win.ctx.storage
    a = db.add_note("Alpha", "x")
    b = db.add_note("Beta", "[[Alpha]]")
    win.ctx.bus.notes_changed.emit()
    win.notes.open_note(a.id)
    win.notes.title_edit.setText("Omega")
    win.notes._on_title_edited()
    assert db.get_note(b.id).body == "[[Omega]]"


def test_make_task_from_line_links_note(win):
    db = win.ctx.storage
    n = db.add_note("Plan", "- [ ] Call the bank !high ^tomorrow")
    win.ctx.bus.notes_changed.emit()
    win.notes.open_note(n.id)
    win.notes.make_task()
    (t,) = db.list_tasks()
    assert t.title == "Call the bank" and t.priority == 3 and t.note_id == n.id and t.due == TODAY + timedelta(days=1)


def test_daily_note_shortcut_path(win):
    win.open_daily()
    assert win.stack.currentWidget() is win.notes
    assert win.notes.title_edit.text() == TODAY.isoformat()


def test_quick_switcher_finds_notes_tasks_and_commands(win, qtbot):
    db = win.ctx.storage
    db.add_note("Quantum ideas", "superposition")
    db.add_task(Task(title="Quantum homework"))
    dlg = QuickSwitcher(win, win.ctx)
    qtbot.addWidget(dlg)
    dlg.field.setText("quant")
    kinds = {dlg.list.item(i).data(Qt.ItemDataRole.UserRole)[0] for i in range(dlg.list.count())}
    assert {"note", "task", "new"} <= kinds
    dlg.field.setText("planner")
    first = dlg.list.item(0).data(Qt.ItemDataRole.UserRole)
    assert first == ("cmd", "nav:planner")
    dlg._accept_current()
    assert dlg.choice == ("cmd", "nav:planner")


def test_focus_timer_logs_minutes(win):
    focus = win.views["dashboard"].focus
    focus._total = 60
    focus._remaining = 0.0
    focus._finish()
    assert win.ctx.storage.stats(date.today())["focus_today"] == 1
    assert focus._mode == "break"


def test_graph_view_lays_out_notes(win, qtbot):
    db = win.ctx.storage
    db.add_note("A", "[[B]]")
    db.add_note("B", "[[A]]")
    win.go("graph")
    gv = win.views["graph"]
    qtbot.waitUntil(lambda: len(gv.canvas.pos) == 2, timeout=5000)
    assert gv.canvas.edges


def test_settings_change_capacity_propagates(win):
    sv = win.views["settings"]
    sv.capacity.setValue(4)
    assert win.ctx.capacity_min == 240


def test_habits_toggle_today_and_past_day(win):
    db = win.ctx.storage
    hv = win.views["habits"]
    hv.add_field.setText("Stretch")
    hv._on_add()
    (h,) = db.list_habits()
    hv.refresh()
    row = hv.rows.itemAt(0).widget()
    row.check.click()
    assert db.habit_days(h["id"]) == {TODAY}
    row = hv.rows.itemAt(0).widget()
    row.strip.day_toggled.emit(TODAY - timedelta(days=2))
    assert db.habit_days(h["id"]) == {TODAY, TODAY - timedelta(days=2)}
    assert "0 of 1" not in hv.summary.text() and "1 of 1" in hv.summary.text()
    hv.add_field.setText("stretch")  # duplicate names are rejected
    hv._on_add()
    assert len(db.list_habits()) == 1


def test_dashboard_habits_card_follows_data(win):
    card = win.views["dashboard"].habits_card
    assert card.isHidden()
    h = win.ctx.storage.add_habit("Read")
    win.ctx.bus.habits_changed.emit()
    assert not card.isHidden() and card.summary.text() == "0 of 1"
    win.ctx.storage.toggle_habit(h, TODAY)
    win.ctx.bus.habits_changed.emit()
    assert card.summary.text() == "1 of 1"


def test_weekly_review_note_is_created_once_and_opened(win):
    db = win.ctx.storage
    iv = win.views["insights"]
    iv.create_review()
    notes = [n for n in db.list_notes() if n.title.startswith("Weekly review")]
    assert len(notes) == 1 and "## Reflection" in notes[0].body
    iv.create_review()
    assert len([n for n in db.list_notes() if n.title.startswith("Weekly review")]) == 1
    assert win.stack.currentWidget() is win.notes and win.notes.current_id == notes[0].id


def test_insights_refresh_ranges(win):
    db = win.ctx.storage
    t = db.add_task(Task(title="x", project="Atlas"))
    db.set_status(t.id, "done", TODAY)
    win.go("insights")
    iv = win.views["insights"]
    for i, days in enumerate((7, 30, 90)):
        iv.range.setCurrentIndex(i)
        assert len(iv.done_chart.values) == days and len(iv.focus_chart.labels) == days


def test_new_note_from_template_and_heading_follows_rename(win):
    nv = win.notes
    nv.new_note("Meeting")
    assert nv.editor.toPlainText().startswith("# Untitled") and "## Agenda" in nv.editor.toPlainText()
    nv.title_edit.setText("Design sync")
    nv._on_title_edited()
    assert nv.editor.toPlainText().startswith("# Design sync")
    note = win.ctx.storage.note_by_title("Design sync")
    assert note and note.body.startswith("# Design sync") and "meeting" in note.tags


def test_command_palette_lists_new_views(win, qtbot):
    dlg = QuickSwitcher(win, win.ctx)
    qtbot.addWidget(dlg)
    dlg.field.setText("review")
    assert dlg.list.item(0).data(Qt.ItemDataRole.UserRole) == ("cmd", "review")
    dlg.field.setText("habits")
    assert dlg.list.item(0).data(Qt.ItemDataRole.UserRole) == ("cmd", "nav:habits")
