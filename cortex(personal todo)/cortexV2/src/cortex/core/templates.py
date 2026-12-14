"""Starter structures for new notes."""
from __future__ import annotations

from datetime import date

TEMPLATES: dict[str, str] = {
    "Blank": "",
    "Meeting": "# {title}\n\n#meeting\n\n**Date:** {date}\n**Attendees:** \n\n## Agenda\n\n- \n\n## Notes\n\n\n## Decisions\n\n- \n\n## Action items\n\n- [ ] \n",
    "Project": "# {title}\n\n#project\n\n## Goal\n\n\n## Why it matters\n\n\n## Milestones\n\n- [ ] \n\n## Related\n\n- [[ ]]\n",
    "Book": "# {title}\n\n#books\n\n**Author:** \n**Started:** {date}\n\n## Key ideas\n\n- \n\n## Quotes worth keeping\n\n\n## How it changes what I do\n\n",
    "Idea": "# {title}\n\n#idea\n\n## The idea in one sentence\n\n\n## Why now\n\n\n## What would prove it wrong\n\n\n## Next small step\n\n- [ ] \n",
    "Decision": "# {title}\n\n#decision\n\n**Date:** {date}\n\n## Context\n\n\n## Options considered\n\n1. \n2. \n\n## Decision\n\n\n## Revisit on\n\n",
}


def render_template(name: str, title: str, today: date) -> str:
    body = TEMPLATES.get(name, "")
    return body.replace("{title}", title).replace("{date}", today.isoformat()) if body else f"# {title}\n\n"
