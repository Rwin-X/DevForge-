# Architecture

## Layers and dependency direction

```
ui (Qt)  ->  core.context / services  ->  core.database, providers, evaluation, experiments  ->  core.domain
```

`core/` imports no Qt. It can be tested and reused without a display; the UI layer only calls services and
shows results. Dependencies are injected through `AppContext` (built once in `app.py`), so there is no global mutable state.

## Decisions

**Skill conventions.** The UI uses the scaffold's kit unchanged except `theme.py` (palette, extra QSS for tabs, trees and list
check indicators) and six extra procedural icons. Long work goes through `run_task` (`ui/workers.py`); pages never call
providers or write to the database from widgets' event handlers beyond short synchronous reads and writes.

**Database.** SQLite through SQLAlchemy 2.0 with `PRAGMA foreign_keys=ON`, WAL, and a busy timeout. Integrity comes from foreign keys with
explicit `ON DELETE` rules (cascade for owned data; `SET NULL` for model and dataset links so history survives deleting them).
There are no ORM relationships: services return detached objects with scalar columns, so the UI can never trigger a lazy load
from the wrong thread. Alembic runs programmatically at startup (`core/database/session.py`); the migration scripts ship
inside the package.

**Immutable versions.** `PromptVersion` rows are never updated. Saving compares a whitespace-normalized content hash with the latest
version; unchanged content creates nothing. Drafts live on the prompt row. Restore and optimizer output both create new versions.

**Provider adapters.** One abstract class (`generate`, `validate_connection`, `get_model_metadata`), shared HTTP plumbing and a typed
error hierarchy (`AuthenticationError`, `RateLimitError`, `ProviderTimeout`, `NetworkError`, `TokenLimitError`, `ServerError`,
`ResponseFormatError`). Adapters receive the key at construction and never log it; `__repr__` omits it. The mock adapter is
deterministic and can simulate each failure class by model identifier.

**Experiments.** `ExperimentSpec` (Pydantic) is stored as the experiment's config. The runner builds a plan (input x version x model x
repeat), executes it with a `should_stop` callback, and writes each run in its own transaction as it completes, so cancellation and
crashes keep partial results. Each run records the rendered prompt, the settings actually used, tokens (flagged when estimated),
cost (only when prices exist), latency and a classified error. A run's model label is snapshotted, so deleting a model keeps history readable.

**Evaluation.** Each criterion has one method. The engine groups criteria by method and stores one `Evaluation` row per method with per-criterion
details. Weighted overall scores always come from local arithmetic over normalized scores of assessed criteria.

**Analytics.** Read-only aggregation over stored rows. `input_signature` (hash of version id and variables) lets model comparison keep only inputs that
two or more models ran. Aggregation runs in a worker thread.

**Concurrency.** The UI thread never waits on the network or on heavy queries. Workers report progress through Qt signals; a cancelled task
does not emit `result`, so pages finalize their state in `on_done`.
