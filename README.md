# FinanLLM

LLM-assisted personal finance analytics. A Streamlit proof of concept, refactored into a tested ports-and-adapters Python package: ingest bank data, classify transactions with a local open-source model (the classifier sends only redacted descriptions), and explore the balance in a multi-page dashboard, a REST API, an MCP server or an executive PDF.

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

![FinanLLM end-to-end demo: overview, filters, categories, transactions, live stream, PII-masked classification, PDF report and dark theme](docs/assets/demo.gif)

*Recorded 2026-12-24 from the real app: sample CSV, offline fake classifier, no network. Gallery and command-line proof: [See it running](#see-it-running).*

## See it running

All images come from the app at this commit, captured on 2026-12-24. The terminal images are real command output, trimmed with "…".

| Overview | Categories |
|---|---|
| ![Overview page: KPIs, monthly income and expenses, spending by category](docs/assets/dashboard.png) | ![Categories page](docs/assets/dashboard-categorias.png) |
| **Classifier: PII masked before any model call** | **Live stream (simulated source)** |
| ![Classifier page: the model receives "Pix para João CPF [CPF]"](docs/assets/dashboard-classifier.png) | ![Ao vivo page with new rows arriving](docs/assets/dashboard-live.png) |
| **Executive report preview ([sample PDF](docs/assets/report-sample.pdf))** | **Dark theme (same design tokens)** |
| ![Relatório page with the executive summary](docs/assets/dashboard-report.png) | ![Overview page in the dark theme](docs/assets/dashboard-dark.png) |

**Interactive operations manual** (served at `/manual`): clickable architecture diagrams, a design-patterns table, and live demos calling the API.

| Architecture (click a block) | Live demos |
|---|---|
| ![Manual: layers diagram with the services panel open](docs/assets/manual-architecture.png) | ![Manual: live health, summary, classify and redact demos](docs/assets/manual-demos.png) |
| **Design patterns and why** | **REST API (OpenAPI)** |
| ![Manual: design patterns table](docs/assets/manual-patterns.png) | ![FastAPI Swagger UI with the route list](docs/assets/api-docs.png) |

**End to end from the command line**: ingest, classify, evaluate, PDF report and the MCP server over stdio:

![Terminal: finanllm ingest, classify, eval, report and MCP tools/list](docs/assets/terminal-e2e.png)

**Docker**: the three images built, containers healthy, and the Host-header guard refusing a foreign host:

![Terminal: docker images, docker ps healthy, /health OK, Host evil.example gets 400](docs/assets/docker-e2e.png)

## What this demonstrates

- **Ports and adapters.** Domain, ports and services have no I/O. Import-linter enforces the dependency rule in the quality gate (`uv run lint-imports`). See the manual: [architecture](docs/manual/index.html#architecture).
- **Design patterns with reasons.** Each pattern is documented with the problem it solves: [patterns](docs/manual/index.html#patterns), [decisions](docs/manual/index.html#decisions).
- **Back end, policies and front ends are separate.** A `presentation` layer (design tokens, formatting rules, view models) lets you restyle the dashboard and the PDF without touching services or data exposure.
- **LLM classification with guardrails.** Ollama (local, open source) first, Claude opt-in; PII is redacted by default before any model call.
- **Many integrations.** CSV, OFX, Databricks, MCP, Kafka, a simulated stream and an HTTP push endpoint.
- **Agent-driven development.** See [Built with agents](#built-with-agents).

## Architecture

```mermaid
flowchart LR
    subgraph Sources["Adapters (I/O)"]
        S1[CSV / OFX]
        S2[Databricks]
        S3[MCP client]
        S4[Kafka / simulated stream]
        S5[LLM: Ollama / Claude / fake]
    end
    subgraph Core["Back end"]
        SV[services] -->|depends on| P[ports] -->|depends on| D[domain]
    end
    subgraph Pol["Policies (presentation)"]
        T[design tokens + themes]
        V[view models]
    end
    subgraph Front["Front ends"]
        F1[Dash dashboard]
        F2[PDF report]
        F3[REST API]
        F4[MCP server]
        F5[CLI]
    end
    Sources -.->|wired only by bootstrap| Core
    Pol -->|depends on| Core
    F1 & F2 -->|depend on| Pol
    F3 & F4 -->|depend on| Core
    F5 -.launches.-> F1 & F2 & F3 & F4
```

Only `bootstrap` imports adapters. Front ends never do.

## Quickstart

1. Install uv from <https://docs.astral.sh/uv/>.
2. Clone the repository.
3. Open a terminal in the repository root.
4. Run `uv sync --extra ui --extra pdf`.
5. Run `uv run finanllm dashboard`.
6. Open <http://127.0.0.1:8050> in a browser.

`uv sync --all-extras` installs everything (about 308 MB).

The default source is the bundled sample CSV and the default provider is the offline `fake` classifier. No network is needed. Run `uv run finanllm --help` for all commands: `ingest`, `classify`, `eval`, `dashboard`, `api`, `mcp`, `report`, `stream-demo`.

### Install only what you need

The core installs `pydantic`, `pydantic-settings`, `typer` and `httpx`. Add extras per use: `ofx`, `api`, `ui`, `mcp`, `pdf`, `databricks`, `kafka`, `anthropic`, or `all`.

| Install (extras) | Packages | Size |
|---|---:|---:|
| core | 22 | 19 MB |
| `api` + `pdf` + `ofx` (api image) | 35 | 63 MB |
| `mcp` + `ofx` (mcp image) | 48 | 64 MB |
| `ui` + `pdf` + `ofx` (dashboard image) | 53 | 147 MB |
| `all` | 90 | 308 MB |

Size on disk of the installed `site-packages` (`uv sync --frozen --no-dev --no-editable`, MiB), measured on Windows on 2026-12-24.

## Docker

One multi-stage `Dockerfile` builds one image per delivery layer, and `docker-compose.yml` runs the API and the dashboard. All three targets were built and smoke-tested on 2026-12-24 with Docker 29.8.0:

| Image | Size | Smoke test |
|---|---:|---|
| `api` | 226 MB | `/health` and `/manual` served from the image |
| `dashboard` | 344 MB | served by waitress; container health check healthy |
| `mcp` | 192 MB | stdio `initialize` and tool listing through `docker run -i` |

The images run as a non-root user (uid 10001) with a read-only virtualenv, and compose publishes ports on 127.0.0.1 only.

1. Run `docker compose up -d --build`.
2. Open <http://127.0.0.1:8050> for the dashboard.

To classify with a local Ollama model, follow [IP-11](docs/manual/index.html#proc-docker): set `FINANLLM_LLM_PROVIDER=ollama`, start with `--profile llm` and pull the model. The compose Ollama image is pinned to `ollama/ollama:0.40.25`. Remote providers are not available in Docker: the images do not include the `anthropic` extra, and compose does not forward `FINANLLM_ALLOW_REMOTE_LLM` or `FINANLLM_ANTHROPIC_API_KEY`.

## Integrations

| Source | Extra | Notes |
|---|---|---|
| CSV | core | Bundled sample in `data/sample/` |
| OFX | `ofx` | Bank statement files |
| Databricks SQL | `databricks` | Query a warehouse table |
| MCP client (source) | `mcp` | Read transactions from another MCP server |
| Simulated stream | core | `finanllm stream-demo` |
| Kafka | `kafka` | Consume a topic |
| HTTP push `POST /transactions` | `api` | API key required when configured |
| MCP server for agents | `mcp` | Least-privilege tools, redacted descriptions |

## Dashboard and report

Pages: Visão geral, Categorias, Transações, Ao vivo, Classificador, Relatório. A light/dark switch is built in. `uv run finanllm report` writes the executive PDF (`pdf` extra). Layout and pages are set in `dashboard.toml`; colors live in theme TOML files under `src/finanllm/presentation/themes`.

## LLM providers

- **Ollama** (recommended): local, open-weight models. Set `FINANLLM_LLM_PROVIDER=ollama`. A non-local `FINANLLM_OLLAMA_HOST` also needs `FINANLLM_ALLOW_REMOTE_LLM=true`.
- **Claude** (opt-in): set `FINANLLM_LLM_PROVIDER=anthropic` and `FINANLLM_ALLOW_REMOTE_LLM=true`. Without the opt-in the provider is refused.
- **fake**: deterministic offline baseline, used by default and in all tests.

Every setting is listed in `.env.example`; copy it to `.env`.

## Security

- PII (CPF, CNPJ, e-mail, card, phone, runs of 6+ digits) is redacted by default before any LLM call and in descriptions returned by MCP tools.
- The classifier sends only the redacted description to a model; amounts and dates stay in the process. MCP tools return transaction data to the connected agent (descriptions redacted).
- Remote LLMs (Claude, or Ollama on another machine) are off unless `FINANLLM_ALLOW_REMOTE_LLM=true`.
- The MCP server is least-privilege: `ingest_csv` is not even listed unless enabled, and then it reads one directory only.
- `POST /transactions` and `POST /classify` require the API key when `FINANLLM_API_KEY` is set; `POST /redact` stays open because it is pure and touches no stored data. GET routes have no key.
- Services bind to localhost by default. The API and the dashboard answer `400 Invalid host header` to a `Host` header that is not in `FINANLLM_ALLOWED_HOSTS` (DNS-rebinding guard); behind a reverse proxy, add its public host name to that list.

Details: [SECURITY.md](SECURITY.md).

## Evaluation

`uv run finanllm eval --provider fake --out <dir>` scores a provider on the golden set (80 labeled descriptions) and writes a Markdown report with per-category scores and a confusion matrix.

| Provider | n | Accuracy | Macro-F1 |
|---|---:|---:|---:|
| fake (offline baseline) | 80 | 0.812 | 0.784 |

Ollama and Claude have not been evaluated yet (no local model or API key was available); only the offline baseline above is measured. Run the same command with `--provider ollama` to compare a real model.

## Tests

`uv run pytest`: 808 tests passing, 98% line coverage (run 2026-12-24). The suite never touches the network, a real LLM, Databricks or Kafka. The gate also runs ruff, mypy (strict on domain, ports, services, presentation and reports) and import-linter.

## Project layout

```
src/finanllm/
  domain/        pure models and rules
  ports/         protocols
  services/      use cases
  adapters/      CSV, OFX, Databricks, Kafka, MCP, Ollama, Claude, fake
  presentation/  tokens, themes, policies, view models
  reports/       PDF renderer
  ui/            Dash dashboard
  api/           FastAPI REST API
  mcp/           MCP server
  cli.py         Typer entry point
  bootstrap.py   the only wiring of adapters
```

## Documentation

- Interactive manual: `docs/manual/index.html`, served at <http://127.0.0.1:8000/manual> by `uv run finanllm api` with live demos ([screenshots](#see-it-running)). Sections: [architecture](docs/manual/index.html#architecture), [patterns](docs/manual/index.html#patterns), [decisions](docs/manual/index.html#decisions), [normal procedures](docs/manual/index.html#procedures-normal), [roadmap](docs/manual/index.html#roadmap), [improvements](docs/manual/index.html#improvements). The section links work when the manual is served (`uv run finanllm api`, then `/manual`); GitHub's file view shows the HTML source.
- [SECURITY.md](SECURITY.md)
- [AGENTS.md](AGENTS.md): guide for coding agents
- [Design spec](docs/superpowers/specs/2026-12-23-modular-architecture-design.md) and [plan](docs/superpowers/plans/2026-12-23-modular-architecture.md)

## Built with agents

The refactor from a Streamlit proof of concept was written as a spec, then a task plan (both linked above). One coding agent implemented each task and a separate reviewer agent checked it. Implementers were required to run the full gate (tests, ruff, mypy and, once the contracts existed, import-linter) before each commit. A GitHub Actions workflow with the same gate (Linux, Windows, core-only) passed on 2026-12-24 and is kept for manual runs only: there is no automatic CI/CD. A human set the goals and made the decisions.

## License

MIT. See [LICENSE](LICENSE).
