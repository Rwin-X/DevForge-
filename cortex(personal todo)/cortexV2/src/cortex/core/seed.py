"""First-run content and a richer demo dataset (used by --demo and screenshots)."""
from __future__ import annotations

import random
from datetime import date, datetime, time, timedelta

from .models import Task
from .storage import Storage

WELCOME = """# Welcome to Cortex

Cortex keeps your plans and your thinking in one place.

## How it works

- **Capture** anything from the dashboard: `Write report !high #work ^fri ~1h30m`
- **Plan** the week by dragging tasks between days
- **Think** in notes and connect ideas with links such as [[Second Brain Basics]]
- **Navigate** with Ctrl+K from anywhere

#start
"""

BASICS = """# Second Brain Basics

A second brain is a place for ideas you want to find again.

- Link notes with double square brackets, for example [[Welcome to Cortex]]
- Ctrl+click a link to open it; a missing note is created for you
- The Backlinks panel shows every note that points here
- Tags like #method are collected automatically
"""


def seed_welcome(db: Storage, today: date) -> None:
    db.add_note("Welcome to Cortex", WELCOME)
    db.add_note("Second Brain Basics", BASICS)
    db.add_task(Task(title="Press Ctrl+K and search for a note", priority=1, due=today))
    db.add_task(Task(title="Capture your first real task on the dashboard", priority=2, due=today, estimate_min=5))
    db.add_task(Task(title="Plan next week in the Planner", priority=1, due=today + timedelta(days=2), estimate_min=20))


def seed_demo(db: Storage, today: date) -> None:
    rnd = random.Random(42)
    seed_welcome(db, today)
    notes = {
        "Product Strategy 2027": "# Product Strategy 2027\n\nThemes: [[Customer Interviews]], [[Pricing Model]], [[Roadmap Q1]].\n\n#strategy #work",
        "Customer Interviews": "# Customer Interviews\n\nPatterns from twelve calls. Feeds [[Product Strategy 2027]] and [[Pricing Model]].\n\n- Onboarding is the top pain point\n- Teams want [[Reading List]] style sharing\n\n#research #work",
        "Pricing Model": "# Pricing Model\n\nThree tiers, usage based. See [[Customer Interviews]].\n\n#strategy #work",
        "Roadmap Q1": "# Roadmap Q1\n\n- [ ] Ship onboarding rewrite\n- [ ] Pricing experiment from [[Pricing Model]]\n\nParent: [[Product Strategy 2027]]\n\n#work #planning",
        "Reading List": "# Reading List\n\nBooks that shape [[Second Brain Basics]] and [[Learning System]].\n\n#books",
        "Learning System": "# Learning System\n\nSpaced repetition, active recall, and writing to think. Related: [[Reading List]].\n\n#method #learning",
        "Health Routine": "# Health Routine\n\nSleep by 23:00, train three times a week, walk after lunch.\n\n#health",
        "Side Project: Orbit": "# Side Project: Orbit\n\nA tiny habit tracker. Notes in [[Learning System]], tasks in the planner.\n\n#project #ideas",
    }
    for title, body in notes.items():
        db.add_note(title, body)
    db.daily_note(today)
    db.daily_note(today - timedelta(days=1))
    projects = ["Atlas", "Home", "Learning", "Orbit"]
    sample = [
        ("Prepare quarterly review deck", 3, 0, "Atlas", ["work"], 120),
        ("Reply to design feedback", 2, 0, "Atlas", ["work"], 30),
        ("Interview synthesis write-up", 3, 1, "Atlas", ["research"], 90),
        ("Book dentist appointment", 1, 1, "Home", ["errand"], 10),
        ("Fix onboarding copy", 2, 2, "Atlas", ["work"], 45),
        ("Read two chapters", 1, 2, "Learning", ["books"], 60),
        ("Plan weekend trip", 0, 3, "Home", ["travel"], 40),
        ("Prototype habit streak widget", 2, 4, "Orbit", ["code"], 180),
        ("Renew passport", 2, -2, "Home", ["admin"], 25),
        ("Send invoice to client", 3, -1, "Atlas", ["finance"], 15),
        ("Review pull requests", 2, 0, "Orbit", ["code"], 45),
        ("Water plants", 0, 0, "Home", [], 10),
    ]
    for title, prio, offset, proj, tags, est in sample:
        t = Task(title=title, priority=prio, due=today + timedelta(days=offset), project=proj,
                 tags=tags, estimate_min=est)
        if title == "Water plants":
            t.recurrence = "weekly"
        db.add_task(t)
    db.add_task(Task(title="Draft blog post about note linking", priority=1, project="Learning", tags=["writing"], estimate_min=90))
    db.add_task(Task(title="Organize photo archive", project="Home", estimate_min=120))
    doing = db.add_task(Task(title="Draft Roadmap Q1 outline", priority=2, status="doing", due=today, project="Atlas", estimate_min=60))
    note = db.note_by_title("Roadmap Q1")
    if note:
        doing.note_id = note.id
        db.update_task(doing)
    for days_ago in range(13, -1, -1):
        for _ in range(rnd.choice([0, 1, 1, 2, 3, 4])):
            t = db.add_task(Task(title=f"Done task {days_ago}-{rnd.randint(100, 999)}", project=rnd.choice(projects)))
            when = datetime.combine(today - timedelta(days=days_ago), time(rnd.randint(9, 18), rnd.randint(0, 59)))
            db.backdate_completion(t.id, when)
        if rnd.random() < 0.8:
            db.log_focus(rnd.choice([25, 50, 75, 100, 125]),
                         when=datetime.combine(today - timedelta(days=days_ago), time(10, 0)))

    for name, p_done in (("Read 20 minutes", 0.8), ("Walk after lunch", 0.65), ("Write in daily note", 0.9), ("No phone before 9", 0.45)):
        hid = db.add_habit(name)
        for days_ago in range(0, 40):
            if rnd.random() < p_done:
                db.toggle_habit(hid, today - timedelta(days=days_ago))
