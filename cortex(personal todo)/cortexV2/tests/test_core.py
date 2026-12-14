from datetime import date, datetime, timedelta

import pytest

from cortex.core.models import Task
from cortex.core.parsing import (extract_tags, extract_wikilinks, format_due, format_estimate,
                                 parse_date_word, parse_estimate, parse_quick_capture, rename_links)
from cortex.core.planner import add_months, next_occurrence, plan_day, rank_tasks, task_score, week_start
from cortex.core.storage import Storage, backup_database, export_markdown

TODAY = date(2026, 12, 7)  # a Monday


# ---------------- parsing ----------------
def test_quick_capture_full():
    p = parse_quick_capture("Write report !high #work #q4 @Atlas_Project ^fri ~1h30m", TODAY)
    assert p.title == "Write report"
    assert p.priority == 3 and p.tags == ["work", "q4"]
    assert p.project == "Atlas Project"
    assert p.due == date(2026, 12, 11)
    assert p.estimate_min == 90


def test_quick_capture_keeps_unparsed_tokens():
    p = parse_quick_capture("Fix bug !urgent ^someday ~x", TODAY)
    assert p.title == "Fix bug !urgent ^someday ~x"
    assert p.priority == 0 and p.due is None


@pytest.mark.parametrize("word,expected", [
    ("today", TODAY), ("tomorrow", TODAY + timedelta(days=1)), ("mon", date(2026, 12, 14)),
    ("+3d", date(2026, 12, 10)), ("+2w", date(2026, 12, 21)), ("2027-01-05", date(2027, 1, 5)),
    ("nonsense", None), ("", None),
])
def test_parse_date_word(word, expected):
    assert parse_date_word(word, TODAY) == expected


@pytest.mark.parametrize("word,expected", [("30m", 30), ("1h", 60), ("1h30m", 90), ("45", 45), ("abc", 0), ("", 0)])
def test_parse_estimate(word, expected):
    assert parse_estimate(word) == expected


def test_wikilinks_and_tags():
    body = "# Title\nSee [[Alpha]], [[alpha|again]] and [[Beta Note]]. #idea #Idea #x-y &#not"
    assert extract_wikilinks(body) == ["Alpha", "Beta Note"]
    assert extract_tags(body) == ["idea", "x-y"]


def test_rename_links_keeps_alias():
    assert rename_links("[[Old]] and [[old|shown]] and [[Other]]", "Old", "New") == \
        "[[New]] and [[New|shown]] and [[Other]]"


def test_formatters():
    assert format_estimate(90) == "1h 30m" and format_estimate(0) == "" and format_estimate(120) == "2h"
    assert format_due(TODAY, TODAY) == "Today"
    assert format_due(TODAY - timedelta(days=3), TODAY) == "3d overdue"
    assert format_due(None, TODAY) == ""


# ---------------- planner ----------------
def test_score_orders_overdue_before_future_and_priority():
    overdue = Task(id=1, title="a", due=TODAY - timedelta(days=2), priority=1)
    high_future = Task(id=2, title="b", due=TODAY + timedelta(days=20), priority=3)
    none = Task(id=3, title="c")
    ranked = rank_tasks([none, high_future, overdue], TODAY)
    assert [t.id for t in ranked] == [1, 2, 3]
    assert task_score(Task(status="done"), TODAY) < 0


def test_plan_day_respects_capacity_and_skips_future():
    tasks = [
        Task(id=1, title="big", due=TODAY, priority=2, estimate_min=240),
        Task(id=2, title="small", due=TODAY, priority=1, estimate_min=60),
        Task(id=3, title="later", due=TODAY + timedelta(days=5), priority=1, estimate_min=30),
        Task(id=4, title="too much", due=TODAY, priority=0, estimate_min=300),
    ]
    chosen, used = plan_day(tasks, TODAY, 360)
    assert [t.id for t in chosen] == [1, 2]
    assert used == 300


def test_plan_day_never_empty_when_single_task_exceeds_capacity():
    chosen, used = plan_day([Task(id=1, title="huge", due=TODAY, estimate_min=600)], TODAY, 120)
    assert len(chosen) == 1 and used == 600


def test_next_occurrence():
    assert next_occurrence(date(2026, 12, 7), "daily", TODAY) == date(2026, 12, 8)
    assert next_occurrence(date(2026, 12, 1), "weekly", TODAY) == date(2026, 12, 8)  # skips the past
    assert next_occurrence(date(2026, 1, 31), "monthly", date(2026, 1, 1)) == date(2026, 2, 28)
    assert next_occurrence(TODAY, "", TODAY) is None
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_week_start():
    assert week_start(date(2026, 12, 9)) == date(2026, 12, 7)
    assert week_start(date(2026, 12, 9), monday_first=False) == date(2026, 12, 6)


# ---------------- storage ----------------
@pytest.fixture()
def db():
    s = Storage(":memory:")
    yield s
    s.close()


def test_task_crud_and_filters(db):
    t = db.add_task(Task(title="Pay rent", due=TODAY, priority=3, project="Home", tags=["bills"]))
    db.add_task(Task(title="Read book", project="Home"))
    db.add_task(Task(title="Late thing", due=TODAY - timedelta(days=1)))
    assert len(db.list_tasks()) == 3
    assert [x.title for x in db.list_tasks(due_on=TODAY)] == ["Pay rent"]
    assert {x.title for x in db.list_tasks(due_on_or_before=TODAY)} == {"Pay rent", "Late thing"}
    assert len(db.list_tasks(project="home")) == 2
    assert [x.title for x in db.list_tasks(tag="bills")] == ["Pay rent"]
    assert db.projects() == ["Home"]
    t.title = "Pay rent now"
    t.status = "done"
    saved = db.update_task(t)
    assert saved.completed_at is not None
    assert len(db.list_tasks(include_done=False)) == 2
    db.delete_task(t.id)
    assert db.get_task(t.id) is None


def test_recurring_completion_spawns_next(db):
    t = db.add_task(Task(title="Water plants", due=TODAY, recurrence="weekly"))
    db.set_status(t.id, "done", TODAY)
    tasks = db.list_tasks()
    open_ones = [x for x in tasks if not x.done]
    assert len(tasks) == 2 and open_ones[0].due == TODAY + timedelta(days=7)
    db.set_status(t.id, "done", TODAY)  # already done: must not spawn again
    assert len(db.list_tasks()) == 2


def test_notes_links_backlinks_graph(db):
    a = db.add_note("Alpha", "Links to [[Beta]] and [[Ghost]] #idea")
    b = db.add_note("Beta", "Back to [[alpha]]")
    assert a.tags == ["idea"]
    assert [n.title for n in db.backlinks(b.id)] == ["Alpha"]
    assert [n.title for n in db.backlinks(a.id)] == ["Beta"]
    assert db.outgoing(a.id) == [("Beta", b.id), ("Ghost", None)]
    nodes, edges = db.graph()
    assert len(nodes) == 2 and sorted(edges) == sorted([(a.id, b.id), (b.id, a.id)])


def test_unique_titles_and_rename_rewrites_links(db):
    a = db.add_note("Alpha", "x")
    dup = db.add_note("alpha", "y")
    assert dup.title == "alpha (2)"
    b = db.add_note("Beta", "See [[Alpha]] and [[Alpha|the first]]")
    db.update_note(a.id, title="Omega")
    assert db.get_note(b.id).body == "See [[Omega]] and [[Omega|the first]]"
    assert [n.title for n in db.backlinks(a.id)] == ["Beta"]


def test_tags_follow_body_edits(db):
    n = db.add_note("T", "#one #two")
    n = db.update_note(n.id, body="#two #three")
    assert n.tags == ["two", "three"]
    assert db.note_tags()[0][1] == 1


def test_search_notes_and_tasks(db):
    db.add_note("Quantum computing", "Qubits and superposition explained")
    db.add_task(Task(title="Buy quantum book"))
    hits = db.search("quant")
    assert {h.kind for h in hits} == {"note", "task"}
    assert [h.title for h in db.search("superpos", kinds=("note",))] == ["Quantum computing"]
    assert db.search("") == [] and db.search("zzzz") == []
    assert [n.title for n in db.list_notes(query="qubits")] == ["Quantum computing"]
    # deleted items leave the index
    note = db.note_by_title("Quantum computing")
    db.delete_note(note.id)
    assert db.search("superposition") == []


def test_daily_note_is_idempotent(db):
    a = db.daily_note(TODAY)
    b = db.daily_note(TODAY)
    assert a.id == b.id and a.title == "2026-12-07" and "daily" in a.tags


def test_stats_streak_and_series(db):
    now = datetime.now().date()
    for i in range(3):
        t = db.add_task(Task(title=f"t{i}"))
        db.set_status(t.id, "done", now)
    db.log_focus(25)
    db.add_task(Task(title="late", due=now - timedelta(days=1)))
    s = db.stats(now)
    assert s["done_today"] == 3 and s["overdue"] == 1 and s["open"] == 1
    assert s["focus_today"] == 25 and s["streak"] == 1
    assert db.completed_by_day(7, now)[-1] == 3
    assert db.focus_minutes_by_day(7, now)[-1] == 25


def test_export_and_backup(tmp_path):
    path = tmp_path / "c.db"
    s = Storage(path)
    s.add_note("A/B: test", "hello #tag")
    s.add_note("a/b: test", "dup name")
    s.close()
    assert export_markdown(str(path), str(tmp_path / "out")) == 2
    files = sorted(p.name for p in (tmp_path / "out").glob("*.md"))
    assert len(files) == 2
    assert "tags: [tag]" in (tmp_path / "out" / files[0]).read_text(encoding="utf-8")
    backup_database(str(path), str(tmp_path / "bk" / "copy.db"))
    assert Storage(tmp_path / "bk" / "copy.db").list_notes()


# ---------------- habits, templates, insights ----------------
from cortex.core.habits import best_streak, completion_rate, current_streak  # noqa: E402
from cortex.core.insights import build_summary, last_full_week, review_markdown, review_title  # noqa: E402
from cortex.core.templates import TEMPLATES, render_template  # noqa: E402


def test_streak_functions():
    days = {TODAY - timedelta(days=i) for i in (0, 1, 2, 5, 6)}
    assert current_streak(days, TODAY) == 3
    assert current_streak(days - {TODAY}, TODAY) == 2  # today still open: count from yesterday
    assert current_streak({TODAY - timedelta(days=3)}, TODAY) == 0
    assert best_streak(days) == 3 and best_streak(set()) == 0
    assert completion_rate(days, TODAY, 10) == 0.5 and completion_rate(days, TODAY, 0) == 0.0


def test_habit_storage_toggle_and_delete(db):
    h = db.add_habit("Read")
    assert db.toggle_habit(h, TODAY) is True
    assert db.habit_days(h) == {TODAY}
    assert db.toggle_habit(h, TODAY) is False and db.habit_days(h) == set()
    db.toggle_habit(h, TODAY)
    db.delete_habit(h)
    assert db.list_habits() == [] and db.habit_days(h) == set()


def test_templates_render():
    assert "Meeting" in TEMPLATES
    body = render_template("Meeting", "Sync", TODAY)
    assert body.startswith("# Sync") and "2026-12-07" in body and "{" not in body
    assert render_template("Blank", "X", TODAY) == "# X\n\n"


def test_summary_and_review_note(db):
    now = datetime.now().date()
    t = db.add_task(Task(title="Ship it", project="Atlas"))
    db.set_status(t.id, "done", now)
    db.log_focus(50, t.id)
    db.log_focus(20)
    h = db.add_habit("Walk")
    db.toggle_habit(h, now)
    db.add_note("Topic", "x")
    s = build_summary(db, now - timedelta(days=6), now)
    assert [x.title for x in s.completed] == ["Ship it"]
    assert s.focus_min == 70 and s.focus_by_project == {"Atlas": 50, "(no project)": 20}
    assert s.completed_by_project == {"Atlas": 1} and round(s.habit_rates["Walk"], 3) == round(1 / 7, 3)
    md = review_markdown(s)
    assert "Tasks completed: **1**" in md and "[[Topic]]" in md and "## Reflection" in md
    assert review_title(date(2026, 12, 7)) == "Weekly review 2026-W50"
    assert last_full_week(date(2026, 12, 9)) == (date(2026, 11, 30), date(2026, 12, 6))
