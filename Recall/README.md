

# Recall

A minimal desktop study app based on spaced repetition, built with Python and PyQt6.

![Dashboard](docs/dashboard.png)

| Study | Cards |
|---|---|
| ![Study](docs/study.png) | ![Cards](docs/cards.png) |

## Features

- Decks with a simplified SM-2 scheduler
- Keyboard review: Space to reveal, 1-4 to grade
- Dashboard: due cards, streak, recall rate, 7-day forecast, activity heatmap
- Card search and editing
- CSV import and export (two columns: front, back; no header row)
- Local SQLite storage, no account, no network

## Run

Python 3.10+

```bash
pip install .
recall
```

## Test

```bash
pip install -e . pytest
python -m pytest
```

## License

[GPL-3.0](LICENSE)
