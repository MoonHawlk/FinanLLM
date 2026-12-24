# AGENTS.md

Guide for coding agents working on FinanLLM. Language: English for code and docs;
category values stay in Portuguese exactly as in the sample CSV.

## Architecture (ports and adapters)

Package `src/finanllm`:

- `domain` — pure models and rules (money is `Decimal`). Imports nothing from `finanllm`.
- `ports` — protocols (sources, classifier, repository, LLM client).
- `services` — use cases. Import only `domain` and `ports`.
- `adapters` — concrete I/O (CSV/OFX, Databricks, MCP client, Kafka, simulated stream, Ollama,
  Anthropic, fake, in-memory repository).
- `presentation` — policies: design-token themes (`themes/*.toml`), color/format rules and
  renderer-neutral view models built from `InsightsView`. No Dash, Plotly or PDF library.
- `reports` — PDF renderer over view models (`pdf` extra).
- `api`, `ui`, `mcp`, `cli` — delivery layers. Never import `finanllm.adapters`.
  `ui` renders presentation view models with a `Theme`. No hex color literals anywhere in the
  package outside the theme TOMLs (enforced by a test; the token validator's error message is
  the one allowed exception). `assets/style.css` uses only `var(--role)`, and a test checks
  those names against the theme roles.
- `bootstrap` — the only module that wires adapters into services.
- `config` — settings from environment (`.env.example`).

Dependency rule (import-linter layers, top to bottom): `cli` → `api` | `ui` | `mcp` →
`reports` → `bootstrap` | `presentation` → `services` → `ports` → `domain`. Only `bootstrap`
imports `adapters`.

## Commands

```
uv sync --all-extras
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run lint-imports
```

## Rules

- No pandas in the core package. `float` only at serialization/visual edges.
- Core deps: pydantic, pydantic-settings, typer, httpx. Optional extras: `ofx`, `api`, `ui`,
  `mcp`, `pdf`, `databricks`, `kafka`, `anthropic`, `all`. A missing extra raises
  `MissingExtraError` with the `pip install "finanllm[<extra>]"` hint.
- Tests never touch the network, a real LLM, Databricks or Kafka. Use the fake provider.
- Write tests first (red, then green).

## Documentation standard

The single interactive manual is `docs/manual/index.html` (no separate Markdown docs).
Write in assertive aviation-manual style: imperative steps, one action per step, explicit
warnings and cautions. Keep `README.md` and `SECURITY.md` as the only Markdown entry points.
`tests/docs/test_manual.py` checks parts of the manual mechanically: cited file paths, CLI
commands and flags, `FINANLLM_*` names, theme tokens, step format, and the recorded demo
payloads (replayed against the API; re-record them when a response changes). Prose claims
are not checked: review them against the code.

## Definition of done

Tests, ruff, mypy and import-linter are green, and the relevant docs are updated.

## Commits

Conventional commit subjects (`feat:`, `fix:`, `docs:`, `chore:`). End every message with:

`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
