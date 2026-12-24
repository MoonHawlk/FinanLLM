# Security

FinanLLM handles personal bank-statement data. The design goal is that **models only see the
data they need**, remote services are opt-in, and open-source local models (Ollama) are the
preferred real provider.

## Assets

- Transaction data (dates, amounts, descriptions, balances) loaded from files, Databricks, MCP or streams.
- Identifiers that can appear inside descriptions: CPF/CNPJ, e-mails, phone and account numbers.
- Secrets: `FINANLLM_API_KEY`, `FINANLLM_ANTHROPIC_API_KEY`, `FINANLLM_DATABRICKS_TOKEN` (all `SecretStr`).

## Trust boundaries

| Boundary | Risk | Control |
| --- | --- | --- |
| LLM provider | Data leaves the process | S1, S2 |
| MCP clients (agents) | Over-broad tool use, file reads; disclosure of tool results to the agent's (possibly remote) model provider | S1, S3 |
| HTTP clients | Unauthorised writes | S4 |
| Input files / descriptions | Prompt injection, malformed data | S5 |
| Configuration | Secret leakage | S6 |

## Controls

- **S1 Data minimisation.** On the classifier path, only the transaction description is sent to
  an LLM, after PII redaction (CNPJ, CPF, e-mail, card, phone, runs of 6+ digits); amounts, dates
  and ids stay in the process. The MCP server is a separate path: its tools return data to the
  connected agent, whose model may be remote (`list_transactions`: id, date, amount, redacted
  description, category, source; `classify_transaction`: category, confidence and rationale; `ingest_csv` (opt-in): counts;
  the other tools: summaries and aggregates). PII redaction is on by default;
  `FINANLLM_REDACT_PII=false` disables it. The same redaction applies
  to descriptions returned by MCP tools (`FINANLLM_MCP_REDACT_OUTPUT=true` by default).
- **S2 Remote LLMs are opt-in.** The `anthropic` provider is refused with a `ConfigError` unless
  `FINANLLM_ALLOW_REMOTE_LLM=true`. `ollama` (local, open-weight models) needs no opt-in.
- **S3 Least-privilege MCP.** Tools are read-only by default. `ingest_csv` is disabled unless
  `FINANLLM_MCP_ALLOW_INGEST=true` and then only reads files inside `FINANLLM_INGEST_DIR`
  (default `data/`). Only relative paths are accepted; absolute, drive and UNC paths and
  anything resolving outside the directory (including via symlinks) are rejected, and errors never
  echo server paths. `list_transactions` returns at most `FINANLLM_MCP_MAX_ROWS` rows (default 500).
  `classify_transaction` rejects empty descriptions and those over 500 characters.
- **S4 API.** `FINANLLM_API_HOST` defaults to `127.0.0.1`. When `FINANLLM_API_KEY` is set,
  `POST /transactions` and `POST /classify` require a matching `X-API-Key` header (constant-time
  comparison, otherwise `401` with `WWW-Authenticate: ApiKey`). GET routes stay open: keep the
  default loopback bind or put a reverse proxy with authentication in front of them.
  `POST /redact` is open on purpose: it is pure (returns the text a model would receive) and
  touches no stored data.
- **S5 Prompt-injection containment.** Descriptions are wrapped in a `<transactions>` block (each
  collapsed to one line with `<`/`>` replaced, so the delimiter cannot be forged) and the system
  prompt states they are untrusted data. Output is schema-constrained and validated
  (allowed categories only), so an injected instruction can at most produce a wrong category.
- **S6 Secrets.** Read only from the environment or `.env` as `SecretStr`; never logged or
  printed in `repr`. `.env` is git-ignored.

## Known limitations

- Redaction is best-effort: **person names are not redacted** (the statement line type and
  merchant are needed for classification), nor are free-text addresses or 4-5 digit numbers.
  Use a local model if descriptions are sensitive.
- The prediction cache (`FINANLLM_CACHE_PATH`) stores normalised descriptions in plain text on disk.
- MCP clients (models) do receive amounts, dates and categories: analysis needs them.
- The API's GET routes return raw, unredacted data to local or authenticated HTTP clients (not models).
- With a remote provider, redacted descriptions are still processed by that third party.
- Prompt-injection containment reduces but cannot eliminate misclassification by a hostile description.
- The API key is a single shared secret; there is no per-user authentication, rate limiting or TLS.

## Reporting a vulnerability

Open a private security advisory on the GitHub repository. Please do not file public issues for
vulnerabilities.
