

# Atlas

A personal knowledge base on plain Markdown files, built with Python and PyQt6.

![Notes](docs/notes.png)

![Graph](docs/graph.png)

## Features

- Editor with live preview and autosave
- `[[wiki links]]` and `[[target|label]]`; clicking a missing link creates the note
- Backlinks, `#tags`, full-text and tag search
- Renaming a note updates the links that point to it
- Clickable graph view (first 150 notes)
- Notes stay as `.md` files in a folder you choose (subfolders are not scanned)

## Run

Python 3.10+

```bash
pip install .
atlas
```

## Test

```bash
pip install -e . pytest
python -m pytest
```

## License

[GPL-3.0](LICENSE)
