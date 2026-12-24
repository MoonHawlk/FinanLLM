# FinanLLM — Modular Architecture Design (Phase 1)

| Field | Value |
|---|---|
| Date | 2026-12-23 |
| Status | Draft for approval |
| Chosen approach | **B** — end-to-end Python with Dash |
| Branch | `feat/arquitetura-modular` |
| Language | All project documentation in English (author's decision) |

---

## 1. Intent and why

FinanLLM is a **portfolio piece**. It must show recruiters and developers three things:

1. The author builds robust solutions with AI agents.
2. The author understands integration with other systems (Databricks, MCP, CSV/OFX, streaming, HTTP).
3. The author documents clearly and develops with agents in a traceable way.

The repository is also a **learning lab**. Each integration must be easy to understand and to run locally, without paid infrastructure.

Guiding principle (author's): **solve the real problem with the smallest sufficient solution.** Approach B follows this principle. The technical debt of that choice must be **explicit and documented**.

## 2. Current state (diagnosis)

| # | Finding | Impact |
|---|---|---|
| D1 | `classificador_llm.py` is a script with no functions; everything runs at import. | Not testable, not reusable. |
| D2 | Model (`llama3.1`), OFX directory and date filter (`2024-03-01`) are hard-coded. | No configuration; hidden behavior. |
| D3 | Classification runs one transaction at a time, with no cache and no structured output. Off-list answers become "Não categorizado". | Slow, fragile, no quality measurement. |
| D4 | The classifier writes `finances.csv`; the dashboard reads `dados_sinteticos.csv`, which has extra columns (`index`, `ID`). | The two modules do not connect. |
| D5 | The classifier's category list (11) differs from the CSV's categories (12; adds `Combustível`). | Inconsistent schema. |
| D6 | `dashboard.py` mixes loading, computation, charts and PDF in 258 lines at module scope. | High coupling; nothing is testable in isolation. |
| D7 | PDF depends on `kaleido` (undeclared); the error is swallowed by `except Exception`. `Styler.applymap` is deprecated. | Feature silently broken. |
| D8 | No `pyproject`, lockfile, tests, lint, CI or external configuration. | No reproducibility. |
| D9 | README says `streamlit run dashboard_financeiro.py` (file does not exist). | Bad first impression for a recruiter. |
| D10 | **Synthetic CSV labels are near-random for expenses**: agreement between description prefix and category is ~20% (e.g. "Cobrança de I.O.F." is spread across all categories). Only `Receitas` is consistent. | The CSV **cannot** serve as ground truth for agent accuracy. |
| D11 | Ollama is installed on this machine, but its configured model directory (`E:\Models`) does not exist; no model is available. | The project must run and demo **without** any LLM. |

## 3. Goals, non-goals, anti-goals

### Goals (Phase 1)

- G1. Decoupled domain core with **ports and adapters**.
- G2. One canonical `Transaction` model used by every source and consumer.
- G3. Source adapters: CSV, OFX, Databricks SQL, streaming (simulated; Kafka optional), **external MCP server (client)**.
- G4. Classifier agent with structured output, pluggable LLM provider (**Ollama and Claude, equal support**), cache and measured evaluation.
- G5. MCP **server** that exposes data and the classifier to external agents.
- G6. **FastAPI** HTTP API over the same services (author's decision).
- G7. **Modular** Dash dashboard: registered widgets, selected by configuration.
- G8. Automated tests, lint, type-check and CI on GitHub Actions.
- G9. Aviation-manual-style documentation (ASD-STE100), ADRs, roadmap and improvements report.
- G10. Traceable agent-driven development: specs, plans and `AGENTS.md` under version control.

### Non-goals (Phase 1)

- N1. React/TypeScript frontend (roadmap, approach A).
- N2. Authentication, multi-user, cloud deployment.
- N3. Persistent database (DuckDB/Delta in roadmap).
- N4. PDF report (replaced by CSV export; PDF in roadmap).

### Anti-goals (failure even if it "works")

- X1. Requiring Databricks, Kafka, Ollama, an API key or network to run the demo or the tests.
- X2. Tests that call a real LLM or the network.
- X3. A widget, API route or MCP tool that reads a data source directly (breaks decoupling).
- X4. Vague, narrative or passive-voice procedures in the docs.
- X5. Layers with no consumer that are not acknowledged as such.

## 4. Constraints

- Python 3.12; `uv` package manager (both available on the machine).
- Windows is the development environment; CI runs on Linux and Windows. Paths via `pathlib`.
- Heavy or optional dependencies go into extras: `[databricks]`, `[kafka]`, `[ollama]`, `[anthropic]`.
- Sample data is synthetic. No real financial data enters the repository.
- Domain vocabulary in data (category names, descriptions) stays in Portuguese because the sample data is Brazilian; code identifiers and docs are in English.

## 5. Approaches considered

| | Approach | Pros | Cons |
|---|---|---|---|
| A | FastAPI + MCP + React/TS (Vite + ECharts) with widget registry | Visible full-stack; full visual customization | Two languages; more code; capability beyond current need |
| **B** | **End-to-end Python: core + Dash + FastAPI + MCP** | Smaller; reuses Plotly; runs natively on Databricks Apps; solves the current problem | UI technical debt (see §7); does not demonstrate frontend |
| C | Keep Streamlit, refactored | Fastest | Weak portfolio differentiation; limited UI modularity |

**Author's choice: B.** Author's reason: it is the smallest solution that solves the problem without inventing needs that do not exist. Approach A is documented as the evolution path, with a migration path (ADR 0001).

## 6. Design

### 6.1 Architecture (ports and adapters)

```
 Sources (adapters)              Core                            Consumers
 ┌───────────────┐       ┌────────────────────────┐        ┌──────────────────┐
 │ CSV           │──┐    │ domain/                │     ┌──│ Dash (ui/)       │
 │ OFX           │──┤    │   Transaction          │     │  ├──────────────────┤
 │ Databricks    │──┤    │   metrics (pure)       │     ├──│ FastAPI (api/)   │
 │ MCP client    │──┼──► │ services/              │ ◄───┤  ├──────────────────┤
 │ Stream (sim.) │──┤    │   ingestion            │     ├──│ MCP server       │
 │ Kafka (opt.)  │──┘    │   classification agent │     │  ├──────────────────┤
 └───────────────┘       │   insights             │     └──│ CLI (Typer)      │
 ┌───────────────┐       │ ports/ (Protocols)     │        └──────────────────┘
 │ LLM: Fake     │─────► │                        │
 │ Ollama/Claude │       └────────────────────────┘
 └───────────────┘
```

Dependency rule: `domain` imports nothing from the project. `services` imports `domain` and `ports`. Adapters and consumers import `services`. **No consumer imports an adapter directly**; composition happens in one module (`bootstrap.py`) from configuration. An import-linter contract (or an equivalent test) enforces this rule in CI.

### 6.2 Directory layout

```
src/finanllm/
  domain/        transaction.py, categories.py, metrics.py
  ports/         sources.py, llm.py, repository.py
  adapters/
    sources/     csv_source.py, ofx_source.py, databricks_source.py,
                 mcp_source.py, simulated_stream.py, kafka_stream.py
    llm/         fake.py, ollama.py, anthropic.py
    repository/  memory.py
  services/      ingestion.py, classification.py, insights.py
  api/           app.py, routes/, schemas.py
  ui/            app.py, filters.py, theme.py, widgets/ (registry.py + one file per widget)
  mcp/           server.py
  cli.py  bootstrap.py  config.py
tests/           unit/, contract/, integration/
data/sample/     transactions_sample.csv, golden_labels.csv
docs/            manual/, adr/, superpowers/specs|plans/, ROADMAP.md, IMPROVEMENTS-REPORT.md
```

### 6.3 Domain

- `Transaction` (Pydantic v2, frozen): `id: str`, `date: date`, `amount: Decimal`, `description: str`, `category: Category | None`, `source: str`, `confidence: float | None`.
- `Category`: a single enum with the 12 CSV categories (includes `Combustível`) plus `UNCATEGORIZED` ("Não categorizado"). Resolves D5.
- `metrics.py`: pure functions: `summary` (income, expenses, balance, savings rate), `by_category`, `top_n`, `monthly_trend`, `group_small_into_other(threshold)`, `month_over_month`.
- Money is `Decimal` in the domain; conversion to `float` happens only at the visualization/serialization edge.

### 6.4 Source ports and adapters

- `TransactionSource` (Protocol): `read() -> Iterator[Transaction]`.
- `TransactionStream` (Protocol): `subscribe() -> Iterator[Transaction]` (blocking, until stopped).
- **CSV**: configurable column mapping (default `Data, Valor, Descrição, Categoria`); ignores `index`; optional `ID`; deterministic `id` (hash) when absent. Resolves D4.
- **OFX**: logic from the current script, encapsulated; configurable encoding.
- **Databricks**: `databricks-sql-connector` (optional extra). Takes `host`, `http_path`, `token` from the environment plus a table or query. Tested with a fake cursor (contract test); never against a real workspace in CI.
- **MCP client** (`mcp_source.py`): connects to an external MCP server (stdio or streamable HTTP), calls a configured tool, maps its JSON result to `Transaction` through a configurable field mapping. Tested against a small fixture MCP server shipped in `tests/fixtures/`.
- **Simulated stream**: emits synthetic transactions at a configurable interval from a seed. **Kafka** (optional extra, `confluent-kafka`) implements the same port.
- **HTTP push**: `POST /transactions` on the API feeds the ingestion service. This is a real consumer for the API: any external system (e.g. a Databricks job or a webhook) can push data.
- **Contract test**: one parametrized suite runs against every source adapter and asserts each emits valid `Transaction` objects.

### 6.5 Classifier agent

- Port `LLMClient`: `classify(batch: list[str], categories: list[Category]) -> list[Prediction]`, `Prediction = {category, confidence, rationale}`.
- Structured output validated by Pydantic; invalid answer → one bounded retry → `UNCATEGORIZED`.
- Batched; on-disk cache keyed by the hash of the normalized description (dates, times and numeric IDs removed before hashing).
- Adapters with **equal support**: `OllamaLLM` (JSON-schema structured output) and `AnthropicLLM` (official SDK, structured output/tool use; current model IDs and API calls taken from the `claude-api` skill and docs at implementation time, not from memory). `FakeLLM` (deterministic keyword rules) is used by tests and is the demo default because no LLM is required (D11, X1).
- **Evaluation**: `finanllm eval --provider ollama|anthropic|fake` compares predictions with `data/sample/golden_labels.csv`. That file holds ~60–100 descriptions labeled by hand with coherent labels, because the synthetic CSV cannot serve as ground truth (D10). Output: accuracy, macro-F1, confusion matrix, latency and (for Claude) token cost, written to `reports/eval-<provider>-<date>.md`. A side-by-side comparison report is produced when several providers are evaluated. Evaluation is opt-in and does not run in CI.

### 6.6 Consumers

All consumers call `services/` in process; none touches an adapter.

- **Dash** (`finanllm dashboard`).
- **FastAPI** (`finanllm api`): `GET /summary`, `GET /transactions`, `GET /insights/by-category`, `GET /insights/monthly-trend`, `POST /transactions` (push ingestion), `POST /classify`, `GET /health`. OpenAPI generated. Tested with `TestClient`. ADR 0004 records that the API is ahead of the immediate need in approach B (author's decision) and names its consumers: HTTP push ingestion now, React frontend later.
- **MCP server** (`finanllm mcp`, official `mcp` SDK, stdio transport): tools `get_summary`, `list_transactions(filters)`, `spending_by_category`, `monthly_trend`, `classify_transaction(description)`, `ingest(source, params)`.
- **CLI** (Typer): `ingest`, `classify`, `eval`, `dashboard`, `api`, `mcp`, `stream-demo`.

### 6.7 Modular dashboard

- **Widget registry**: each widget is a class with `id`, `title`, `size` and `render(view: InsightsView) -> Component`. `render` is a pure data-to-component function and registers no callbacks.
- **One central callback**: filters (month range, categories, source) → `InsightsView` → re-render active widgets. This concentrates Dash coupling at one point and mitigates the debt in §7.
- **Selection by configuration**: `dashboard.toml` lists active widgets and their order. Adding a widget = one new file + one registry id.
- Phase 1 widgets: KPI tiles (income, expenses, balance, savings rate, change vs previous month); monthly income × expenses trend; expenses by category (sorted horizontal bars); category mix over months; top 5 income and top 5 expenses; filterable transaction table with CSV export; live stream feed (when the source is a stream, refreshed by `dcc.Interval`).
- Visuals and palette follow the `dataviz` skill (loaded before any chart code is written); the theme lives in one module.

### 6.8 Configuration

`pydantic-settings`; `FINANLLM_*` variables and a `.env` file (git-ignored); `.env.example` committed. Source, LLM provider, model, paths and active widgets are all configurable.

### 6.9 Quality

- `pytest` + `pytest-cov`; coverage target ≥ 85% on `domain` and `services`.
- `ruff` (lint + format), `mypy --strict` on `domain`, `ports`, `services`.
- `pre-commit`; GitHub Actions: lint, type-check, tests on Linux and Windows.
- UI tests: unit tests of each widget's `render` + app assembly smoke test.

### 6.10 Documentation (aviation-manual style)

- **Standard**: ASD-STE100 (Simplified Technical English). `docs/manual/00-style-guide.md` defines checkable rules:
  - one instruction per sentence;
  - active voice, imperative mood in procedures;
  - procedural sentences of at most 20 words, descriptive ones at most 25;
  - fixed terminology (one term = one meaning), with a glossary;
  - **WARNING** (risk of data loss or security exposure), **CAUTION** (risk of malfunction) and **NOTE** (supporting information) blocks, placed **before** the step they apply to;
  - checklists in `ITEM ........ STATE` format.
- **Operations manual** (`docs/manual/`): 01 System description; 02 Normal procedures (install, run); 03 Integration procedures (CSV, OFX, Databricks, stream/Kafka, HTTP push, MCP server, MCP client, LLM providers); 04 Abnormal procedures (troubleshooting); 05 Checklists.
- **ADRs** (`docs/adr/`):
  - 0001 Dash instead of React (debt and migration path);
  - 0002 Ports and adapters;
  - 0003 LLM provider abstraction and evaluation;
  - 0004 FastAPI in Phase 1;
  - 0005 Curated golden set instead of the synthetic CSV;
  - 0006 MCP as both server and client.
- Recruiter-facing `README.md`: what it is, dashboard screenshot, diagram, "run in 3 commands", links to manual, ADRs and report.
- `docs/ROADMAP.md` and `docs/IMPROVEMENTS-REPORT.md`. The report lists only what was **actually implemented and verified**, with evidence (commands, test results, commit references).

### 6.11 Agent-driven development

- Flow: spec (this document) → plan (`docs/superpowers/plans/`) → execution with `superpowers:subagent-driven-development`, TDD and per-task review.
- `AGENTS.md` (with `CLAUDE.md` pointing to it) under version control: architecture rules (dependency rule), commands, documentation standard, definition of done.
- Small commits, one per plan task, with co-authorship recorded. The git history becomes evidence of the process.

## 7. Technical debt accepted with approach B

Recorded in ADR 0001 in plain language:

| # | Debt | Consequence | Phase 1 mitigation |
|---|---|---|---|
| T1 | Dash callbacks couple UI state and update logic. | Complex interactions (chained drill-down, cross-filtering) grow into callbacks that are hard to test. | One central callback; widgets as pure functions. |
| T2 | Visual customization limited to what Dash/Plotly expose. | Custom layouts and interactions require custom React components. | Central theme; widget registry. |
| T3 | Dashboard does not demonstrate frontend skills. | Smaller reach for full-stack roles. | Explicit approach A roadmap. |
| T4 | In-memory state per process. | Does not scale horizontally; stream, API and dashboard must share one process to share data. | `Repository` port allows swapping in DuckDB/Delta without touching consumers. |
| T5 | Understanding the solution requires ports/adapters plus the Dash callback model. | Steeper entry for contributors. | Manual, ADRs, diagram. |
| T6 | Two server processes in Python (Dash on Flask, FastAPI on ASGI). | Duplicated serving concerns. | Single `bootstrap`; roadmap item: mount Dash under FastAPI (WSGI middleware) or unify in approach A. |

**Migration path to A:** services do not change; the FastAPI layer already exists. Each registry widget becomes a React component that consumes an endpoint named after its `id`. `dashboard.toml` is served by the API. Dash can coexist during the transition.

## 8. Roadmap (summary; detail in `docs/ROADMAP.md`)

- **Phase 1** (this design): all goals in §3.
- **Phase 2 — Data**: DuckDB repository; Delta Lake/Unity Catalog via Databricks; incremental ingestion; anomaly and recurring-payment detection.
- **Phase 3 — Agents**: natural-language insights agent ("why did I spend more in May?") using the MCP tools; observability (traces, cost per call); prompt/version registry.
- **Phase 4 — Approach A**: React/TS + ECharts over the existing API; deploy on Databricks Apps; authentication.
- **Phase 5 — Product**: PDF report; multi-user; budgets and goals.

## 9. Designer's calls (open to review)

- `uv` + `src/` layout + Typer + pydantic-settings.
- In-memory repository in Phase 1 (DuckDB in roadmap), per the smallest-solution principle.
- PDF removed from Phase 1; CSV export instead.
- Sample CSV moved to `data/sample/`; old files (`dashboard.py`, `classificador_llm.py`) removed after migration; git history keeps the originals.
- `FakeLLM` is the demo default; Ollama and Claude are selected by configuration (D11).
- MCP server transport: stdio. MCP client supports stdio and streamable HTTP.
- HTTP push ingestion added so the API has a real consumer in Phase 1.

## 10. Author's decisions (2026-12-23)

- Approach B, with approach A documented and B's debt made explicit.
- All documentation in English.
- MCP: FinanLLM both exposes a server and consumes external servers.
- FastAPI included in Phase 1.
- Ollama and Claude supported equally; evaluation compares them.

## 11. Left to the implementer

Internal function names, exact Dash table component (`dash_table` vs `dash-ag-grid`), fine grid layout, on-disk cache format, `FakeLLM` keywords, fixture MCP server details.

## 12. Addendum (2026-12-23, author's request): security and open-source-first

The author added two requirements during execution:

1. **Security — models only see what they need.**
   - S1. Data minimization: the classifier sends only the transaction description to any LLM, after PII redaction (CPF/CNPJ, account/card numbers and long digit runs, e-mails, phone numbers). Amounts, dates, ids and other fields never leave the process. Redaction runs in `services` for every provider, and is on by default (`FINANLLM_REDACT_PII=true`).
   - S2. Remote LLMs are opt-in: a provider that sends data to a third party (Claude) requires `FINANLLM_ALLOW_REMOTE_LLM=true`; otherwise bootstrap refuses to build it with a clear error.
   - S3. MCP server is least-privilege: read-only tools by default; `ingest_csv` is disabled unless `FINANLLM_MCP_ALLOW_INGEST=true`, and then only reads files inside `FINANLLM_INGEST_DIR` (default `data/`; resolved paths outside it are rejected). Tool results are capped (max 500 rows).
   - S4. API: binds to `127.0.0.1` by default; mutating routes (`POST /transactions`, `POST /classify`) require the `X-API-Key` header when `FINANLLM_API_KEY` is set.
   - S5. Prompt-injection containment: descriptions are treated as data (delimited in the prompt, never as instructions); output is schema-constrained and validated, so an injected instruction can at most yield a wrong category.
   - S6. Secrets only via env/`.env` (SecretStr), never logged; `SECURITY.md` documents the threat model.
2. **Open-source models first.** Ollama (local, open-weight models such as Llama 3.1 / Qwen) is the recommended real provider and appears first in docs, CLI help and evaluation. Claude remains supported as an opt-in remote provider (S2). ADR 0007 records the decision.

The operations manual (Task 17) must include a practical section: main functions, the adopted architecture, and the decisions taken (linking the ADRs).

## 13. Addendum (2026-12-23, author's request): lean dependencies, Docker, repository presentation

- D1. The core install carries only what the domain, services, CSV source, CLI and Ollama client need. Every delivery layer and integration is an extra (`ofx`, `api`, `ui`, `mcp`, `databricks`, `kafka`, `anthropic`, `all`).
- D2. Docker: one multi-stage `Dockerfile` with a target per delivery layer (`api`, `dashboard`, `mcp`), each installing only its extras; non-root runtime; `docker-compose.yml` with an optional `ollama` profile (open-source-first, §12).
- D3. Repository presentation: description, topics, license and badges are updated to match the delivered project. GitHub settings change only after the author confirms the exact text.

## 14. Addendum (2026-12-23, author's request): styling protocol, multi-page dashboard, PDF report, interactive manual

### 14.1 Three explicit zones: back end, front end, policies
- **Back end** = `domain`, `ports`, `services`, `adapters`, `api`, `mcp`. It produces data (`InsightsView`), never colors, fonts or labels.
- **Policies** = new package `finanllm.presentation` (pure Python, no Dash, no Plotly, no PDF library):
  - `tokens.py` — the **design-token protocol**: a frozen `Theme` with semantic roles only (`surface`, `page`, `ink_primary`, `ink_secondary`, `grid`, `axis`, `border`, `good`, `critical`, `warning`, `series` (8 ordered slots), `other`, `font_family`, `radius_px`, `space_px`). Themes are TOML files in `presentation/themes/` (`light`, `dark`, `print`); `load_theme(name)` validates that every role exists. Values come from the validated dataviz palette (light and dark columns).
  - `policies.py` — the rules every renderer obeys: color policy (category → fixed series slot; income slot 1, expenses slot 2; folded categories → `other`), format policy (pt-BR money, percent, dates), accessibility policy (identity never by color alone: legends, glyphs, labels).
  - `viewmodels.py` + `presenters.py` — renderer-neutral view models (`KpiTile`, `SeriesChart`, `BarList`, `TableModel`, `ReportModel`) built from `InsightsView`. Colors in view models are **role names**, never hex.
- **Front end** = renderers that turn view models + a `Theme` into pixels: `finanllm.ui` (Dash/Plotly) and `finanllm.reports` (PDF). CSS is generated from the theme as custom properties; stylesheets use only `var(--role)`.
- Rule: a new visual style = a new theme TOML; a new front end (React, approach A) = a new renderer over the same view models. Neither touches the back end. Import-linter enforces `services` ← `presentation` ← (`ui`, `reports`), and a test forbids hex color literals outside the theme files.

### 14.2 Multi-page dashboard
Pages are declared in `dashboard.toml` (`[[pages]]` with `id`, `title`, `path`, `widgets`). Default pages: **Visão geral**, **Categorias**, **Transações**, **Ao vivo**, **Classificador** (type a description → see the redacted text the model receives and the predicted category), **Relatório** (executive preview + PDF download). A global filter bar and a theme switch (light/dark) persist across pages.

### 14.3 PDF executive report
For management: one or two A4 pages — period and filters, KPI block with month-over-month change, monthly income vs expenses chart, top expense categories, top five expenses, and a data/method note. Built from `ReportModel` with the `print` theme, rendered with `fpdf2` (pure Python, extra `pdf`; charts drawn as vector shapes, so no headless browser). Available from the dashboard (Relatório page), the API (`GET /report.pdf` with the same filter params) and the CLI (`finanllm report`).

### 14.4 Interactive aviation-style manual (author's decision: single HTML file)
`docs/manual/index.html`, one self-contained page, also served by the API at `/manual` and publishable to GitHub Pages. It replaces the planned separate manual/ADR/roadmap/report Markdown files. Sections: system description; architecture (clickable Mermaid diagrams — click a block to open its responsibilities, files and patterns); **design patterns used and why** (pattern, where, problem solved, trade-off); normal, integration and abnormal procedures in ASD-STE100 style with WARNING/CAUTION/NOTE and checklists the reader can tick (saved in the browser); **live demos** ("Try it") that call the local API (`/health`, `/summary`, `/classify`, new pure `POST /redact`) and fall back to recorded responses when offline; decisions (ADRs 0001–0008); security controls; roadmap; improvements report. README.md and SECURITY.md stay as the GitHub entry points and link to the manual.
