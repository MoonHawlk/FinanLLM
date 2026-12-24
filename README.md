# FinanLLM

LLM-assisted personal finance analytics: ingest bank data, classify transactions with a local open-source model, and explore the balance in a multi-page dashboard or an executive PDF.

[![CI](https://github.com/MoonHawlk/FinanLLM/actions/workflows/ci.yml/badge.svg)](https://github.com/MoonHawlk/FinanLLM/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](#license)

![Dashboard overview](docs/assets/dashboard.png)

More views: [categories](docs/assets/dashboard-categorias.png), [dark theme](docs/assets/dashboard-dark.png), [PDF executive report](docs/assets/report-sample.pdf).

## What this demonstrates

- **Ports and adapters.** Domain, ports and services have no I/O. Import-linter enforces the dependency rule in CI. See the manual: [architecture](docs/manual/index.html#architecture).
- **Design patterns with reasons.** Each pattern is documented with the problem it solves: [patterns](docs/manual/index.html#patterns), [decisions](docs/manual/index.html#decisions).
- **Back end, policies and front ends are separate.** A `presentation` layer (design tokens, formatting rules, view models) lets you restyle the dashboard and the PDF without touching services or data exposure.
- **LLM classification with guardrails.** Ollama (local, open source) first, Claude opt-in; PII is redacted before any model call.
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
2. Clone the repository and enter the folder.
3. Run `uv sync --extra ui --extra pdf`.
4. Run `uv run finanllm dashboard`.
5. Open <http://127.0.0.1:8050> in a browser.

`uv sync --all-extras` installs everything (about 307 MB).

The default source is the bundled sample CSV and the default provider is the offline `fake` classifier. No network is needed. Run `uv run finanllm --help` for all commands: `ingest`, `classify`, `eval`, `dashboard`, `api`, `mcp`, `report`, `stream-demo`.

### Install only what you need

The core installs `pydantic`, `pydantic-settings`, `typer` and `httpx`. Add extras per use: `ofx`, `api`, `ui`, `mcp`, `pdf`, `databricks`, `kafka`, `anthropic`, or `all`.

| Docker image extras | Packages | Size |
|---|---:|---:|
| core | 22 | 20 MB |
| `api` + `pdf` + `ofx` | 35 | 63 MB |
| `mcp` + `ofx` | 48 | 64 MB |
| `ui` + `pdf` + `ofx` (dashboard) | 52 | 146 MB |
| `all` | 89 | 307 MB |

Measured with uv on 2026-12-23.

## Docker

Docker files are provided (`Dockerfile`, `docker-compose.yml`); the images have not been build-verified on the author's machine yet.

1. Run `docker compose up api dashboard`.
2. Open <http://127.0.0.1:8050> for the dashboard.

To add a local Ollama server, run `docker compose --profile llm up`.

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
| MCP server for agents | `mcp` | Least-privilege tools, redacted output |

## Dashboard and report

Pages: Visão geral, Categorias, Transações, Ao vivo, Classificador, Relatório. A light/dark switch is built in. `uv run finanllm report` writes the executive PDF (`pdf` extra). Layout and pages are set in `dashboard.toml`; colors live in theme TOML files under `src/finanllm/presentation/themes`.

## LLM providers

- **Ollama** (recommended): local, open-weight models. Set `FINANLLM_LLM_PROVIDER=ollama`.
- **Claude** (opt-in): set `FINANLLM_LLM_PROVIDER=anthropic` and `FINANLLM_ALLOW_REMOTE_LLM=true`. Without the opt-in the provider is refused.
- **fake**: deterministic offline baseline, used by default and in all tests.

Copy `.env.example` for every setting.

## Security

- PII (CPF, CNPJ, e-mail, phone, long numbers) is redacted before any LLM call and in MCP outputs.
- The classifier sends only the redacted description to a model; amounts and dates stay in the process. MCP tools return transaction data to the connected agent (descriptions redacted).
- Remote LLMs are off unless `FINANLLM_ALLOW_REMOTE_LLM=true`.
- The MCP server is least-privilege: ingest is disabled by default and limited to one directory.
- API POST routes accept an API key (`FINANLLM_API_KEY`); `POST /redact` stays open because it is pure and touches no stored data. Services bind to localhost by default.

Details: [SECURITY.md](SECURITY.md).

## Evaluation

`uv run finanllm eval --provider fake --out <dir>` scores a provider on the golden set (80 labeled descriptions) and writes a Markdown report with per-category scores and a confusion matrix.

| Provider | n | Accuracy | Macro-F1 |
|---|---:|---:|---:|
| fake (offline baseline) | 80 | 0.812 | 0.784 |

Run the same command with `--provider ollama` to compare a real model.

## Tests

`uv run pytest`: 550 tests passing, 98% line coverage (run 2026-12-23). The suite never touches the network, a real LLM, Databricks or Kafka. CI also runs ruff, mypy (strict on domain, ports, services, presentation and reports) and import-linter.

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

- Interactive manual: `docs/manual/index.html`, served at <http://127.0.0.1:8000/manual> by `uv run finanllm api` with live demos ([screenshot](docs/assets/manual.png)). Sections: [architecture](docs/manual/index.html#architecture), [patterns](docs/manual/index.html#patterns), [decisions](docs/manual/index.html#decisions), [normal procedures](docs/manual/index.html#procedures-normal), [roadmap](docs/manual/index.html#roadmap), [improvements](docs/manual/index.html#improvements). The section links work when the manual is served (`uv run finanllm api`, then `/manual`) or published on GitHub Pages; GitHub's file view shows the HTML source.
- [SECURITY.md](SECURITY.md)
- [AGENTS.md](AGENTS.md): guide for coding agents
- [Design spec](docs/superpowers/specs/2026-12-23-modular-architecture-design.md) and [plan](docs/superpowers/plans/2026-12-23-modular-architecture.md)

## Built with agents

The refactor from a Streamlit proof of concept was written as a spec, then a task plan. Each task was implemented by one agent subagent and checked by a separate reviewer subagent, with a ledger recording the outcome. Tests, lint, types and architecture contracts gate every commit. A human set the goals and made the decisions.

## License

MIT (the `LICENSE` file is added separately).
