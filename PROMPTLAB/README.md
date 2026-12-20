

# PROMPTLAB

A desktop studio for prompt engineering: design and version prompts, run them against several models,
compare the answers side by side, score them, optimize them, and track latency, tokens and estimated cost.
Built with Python 3.11+ and PyQt6, following the `pyqt6-desktop-scaffold-v2` skill (Tier L).

![Dashboard](docs/screenshots/dashboard.png)

| | |
|---|---|
| ![Prompt Workspace](docs/screenshots/prompts.png) | ![Experiments](docs/screenshots/experiments.png) |
| ![Analytics](docs/screenshots/analytics.png) | ![Optimizer](docs/screenshots/optimizer.png) |

All screenshots use the clearly labeled demo data (see "Demo mode").

## Features

| Module | What it does |
|---|---|
| Dashboard | Counts, latency, estimated cost and four charts, all computed from stored runs. |
| Prompt Workspace | Projects, folders, tags, search. Seven structured sections with `{{variable}}` highlighting, validation, live preview, autosaved drafts, immutable versions, per-section diff, restore-as-new-version. |
| Experiments | Prompt versions x models x test inputs (manual or dataset), repeats, retries, background execution with progress and cancel, partial results kept, side-by-side view, run inspector, CSV/JSON export, retry of failed runs. |
| Model Registry | OpenAI, Anthropic, Google Gemini, OpenAI-compatible endpoints, Ollama and an offline mock. Keys go to the OS credential store. Connection test. Optional per-model prices for cost estimates. |
| Evaluation | Seven built-in criteria plus custom ones, each with weight, range and method. Rule-based, reference-based and LLM-as-a-judge (validated with Pydantic). |
| Prompt Optimizer | Structure analysis, model-assisted proposal, per-change accept/reject with diff, saved as a **new version** (never overwrites), then an A/B run on identical test cases. |
| Dataset Manager | CSV/JSON import with per-row error reporting, export, categories, tags, expected answers. |
| Analytics | Success/error rate, latency, tokens, cost, scores by model and prompt version, rankings, history. Model comparison can be restricted to shared inputs, and differing generation settings are disclosed. |
| Settings | Accent, defaults, database location, backup/restore, full JSON export, log level, about. |

## Install and run

```bash
python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python main.py
```

Options: `--data-dir PATH` (database, logs, backups) and `--db FILE`. Environment variables
`PROMPTLAB_DATA_DIR` and `PROMPTLAB_DB_PATH` do the same (an optional `.env` file is read if
`python-dotenv` is installed; see `.env.example`).

Default data folder: `%APPDATA%\PromptLab`, `~/Library/Application Support/PromptLab`, or
`~/.local/share/PromptLab`.

### Fonts

The design uses JetBrains Mono and Inter. Fonts are not bundled (no binary assets in the repo). Install them
system-wide, or drop the `.ttf`/`.otf` files into `assets/fonts/`; they are registered at startup.
Without them the interface falls back to Segoe UI / Helvetica Neue / DejaVu and a system monospace font.

## First steps

1. Open **Model Registry**, click **New model**, choose a provider, enter the model identifier exactly as the provider
   names it, paste the API key, **Save**, then **Test connection**. Optionally enter prices per million tokens
   to enable cost estimates; without them cost is shown as "unavailable".
2. Create a prompt in **Prompt Workspace** and save a version.
3. Open **Experiments**, tick versions and models, enter test inputs (or pick a dataset), **Run experiment**.

No API key? Use the provider **Mock (offline, deterministic)**, or load demo data from the Dashboard.

## Demo mode

On an empty database the Dashboard offers **Load demo data**. It creates a project, prompts, datasets, two mock
models and four experiments spread over recent days, all flagged `is_demo`, named "Demo ..." or "[DEMO] ...", and
announced by a banner. The runs come from the offline mock provider, so the text, latencies and token counts are
synthetic. **Remove demo data** deletes only demo objects. The data is deterministic: loading it twice gives the same figures.

## Evaluation: what the scores mean

* **Rule-based** (deterministic): word/character limits, required or forbidden text, regular expressions, JSON validity and keys,
  and consistency across repeats. Measures only what the rules encode.
* **Reference-based** (deterministic): bag-of-words overlap (F1, recall) against the expected answer. It is lexical:
  a correct paraphrase can score low, a wrong answer reusing the same words can score high.
* **LLM-as-a-judge** (AI-generated): a separate evaluator model returns JSON that is validated (structure, criterion keys,
  score ranges). Malformed output gets one repair attempt, then is stored as `invalid_output`; it never crashes the app.
  The overall score is **recomputed locally** as the weighted mean of normalized criterion scores; the model's own claim is
  stored for audit only. The response under evaluation is wrapped in per-call random delimiters and the judge is told to
  treat it as data. These scores are opinions, labeled as such everywhere they appear.

Criteria that cannot be assessed (for example reference-based without an expected answer) are reported as "not assessed"
and excluded from the mean; they never count as zero.

## Security model

* API keys live only in the OS credential store (`keyring`). The database holds an opaque reference name. If no credential
  store exists (some headless Linux setups) the app refuses to save keys instead of falling back to plaintext.
* Keys are redacted from logs, error messages stored with runs, and UI output. Exports and backups never contain keys.
* Variable names that look like secrets (`api_key`, `token`, `password`...) are never substituted into prompts.
* Template rendering is single-pass: a value containing `{{other}}` is not expanded again.
* Imported files are size-limited, UTF-8 checked, validated per row, and never executed. CSV export neutralizes cells that
  spreadsheets would treat as formulas (and import reverses it).
* Model output is treated as untrusted data and is only ever displayed or stored.
* HTTP redirects are not followed by the provider client (prevents forwarding auth headers to another host).
* Deleting a prompt with experiment history, a project with prompts, or restoring a backup requires explicit confirmation;
  a restore first saves a safety copy of the current database.

## Project layout

```
main.py                     source-checkout launcher
src/promptlab/
  app.py                    entry point
  core/                     pure Python, no Qt imports
    domain/                 template engine, parameter schemas
    database/               SQLAlchemy models, sessions, backup/restore
    providers/              adapters: openai, anthropic, gemini, ollama, openai-compatible, mock
    evaluation/             rules, reference, judge, engine
    experiments/            runner (planning, execution, cancel), cost
    services/               projects, prompts, models, datasets, evaluation, optimizer, analytics, exports
    context.py              dependency container
    demo.py                 deterministic demo data
  migrations/               Alembic (baseline 0001)
  ui/                       kit (theme, widgets, dialogs, workers) + pages/
tests/{unit,integration,ui}
scripts/                    build_executable.py, capture_screenshots.py
docs/ARCHITECTURE.md
```

See `docs/ARCHITECTURE.md` for the design decisions.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest              # 158 tests, offscreen Qt, no network, no API keys
```

Provider adapters are tested with `httpx.MockTransport` (request shape, parsing, every error class). The UI tests drive the real
pages: they check that the event loop keeps ticking while slow requests run, that cancellation keeps partial results,
and that workers run off the main thread.

Regenerate the screenshots with `python scripts/capture_screenshots.py docs/screenshots`.

## Packaging

```bash
pip install -r requirements-dev.txt
python scripts/build_executable.py            # folder build in dist/PROMPTLAB
python scripts/build_executable.py --onefile  # single file (slower start)
```

Build on the operating system you target; PyInstaller does not cross-compile. The Linux folder build was started and
verified here (migrations run from the bundled scripts, clean exit with `--smoke-test`); it is about 400 MB because Qt is
bundled whole. Windows and macOS builds were not tested.

## Limitations

* **Providers were not tested against live APIs.** The adapters implement the documented request and response formats of each provider
  and are verified against mocked HTTP only. Provider-specific parameter rules change (for example some OpenAI models reject
  `temperature`; the adapter retries once without it). Expect to adjust an adapter if a provider changes its API.
  Use the connection test and a one-run experiment first.
* Cancellation takes effect between requests; a request already in flight finishes (bounded by the model's timeout).
* Experiments run sequentially, one request at a time.
* Token counts come from the provider when reported; otherwise they are estimated (about 4 characters per token) and marked `~`.
  There is no built-in price table, deliberately: prices go stale, so you enter them per model.
* Folders are a path string on a prompt (for example `support/tier1`), not a separate table.
* The editor is a themed `QPlainTextEdit` with syntax highlighting; it has no autocomplete or line numbers.
* Only the Linux build and offscreen UI were exercised. Windows and macOS were not.
* Only a baseline Alembic migration exists; add new revisions with `alembic revision --autogenerate`.

## License

GNU GPL v3 (see `LICENSE`). PyQt6 is distributed under the GPL v3 (or a commercial license from Riverbank); an application
that imports it under the GPL must itself be GPL-compatible. If you hold a PyQt commercial license you may relicense your own code.

## Tested with

Python 3.12.3, PyQt6 6.12.1, SQLAlchemy 2.1.10, Alembic 1.20.1, Pydantic 2.14.4, httpx 0.29.0, keyring 25.7.0,
pyqtgraph 0.14.0, pytest 9.2.0, pytest-qt 4.5.0, PyInstaller 6.22.3, on Linux.
