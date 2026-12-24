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
| HTTP clients | Unauthorised writes, DNS rebinding | S4 |
| Input files / descriptions | Prompt injection, malformed data | S5 |
| Configuration | Secret leakage | S6 |

## Controls

- **S1 Data minimisation.** On the classifier path, only the transaction description is sent to
  an LLM, after PII redaction (CNPJ, CPF, e-mail, card, phone, runs of 6+ digits); amounts, dates
  and ids stay in the process. The MCP server is a separate path: its tools return data to the
  connected agent, whose model may be remote (`list_transactions`: id, date, amount, redacted
  description, category, source; `classify_transaction`: category, confidence and rationale;
  `ingest_csv` (opt-in): read, added, classified and skipped counts; the other tools: summaries and aggregates). PII redaction is
  on by default; `FINANLLM_REDACT_PII=false` disables it. The same redaction applies to MCP
  tool output (`FINANLLM_MCP_REDACT_OUTPUT=true` by default): `list_transactions` masks the
  description, the free-text `source` and any id that is not a derived hash.
- **S2 Remote LLMs are opt-in.** The `anthropic` provider is refused with a `ConfigError` unless
  `FINANLLM_ALLOW_REMOTE_LLM=true`. `ollama` needs no opt-in when `FINANLLM_OLLAMA_HOST` is a
  loopback address, `localhost` or the compose service `ollama`; any other host sends
  descriptions off the machine and is refused without the same opt-in. A remote provider with
  `FINANLLM_REDACT_PII=false` is allowed, but a WARNING is logged. The Docker images cannot use
  a remote provider: they lack the `anthropic` extra and compose forwards neither
  `FINANLLM_ALLOW_REMOTE_LLM` nor `FINANLLM_ANTHROPIC_API_KEY`.
- **S3 Least-privilege MCP.** Tools are read-only by default. `ingest_csv` is not registered
  (agents do not see it) unless `FINANLLM_MCP_ALLOW_INGEST=true`, and then it only reads existing
  `.csv` files inside `FINANLLM_INGEST_DIR` (default `data/`). Only relative paths are accepted;
  absolute, drive and UNC paths, anything resolving outside the directory (including via
  symlinks), directories, device names and non-`.csv` files are rejected, and errors never echo
  server paths. `list_transactions` returns at most `FINANLLM_MCP_MAX_ROWS` rows (default 500).
  `classify_transaction` rejects empty descriptions and those over 500 characters.
- **S4 API.** `FINANLLM_API_HOST` defaults to `127.0.0.1`. When `FINANLLM_API_KEY` is set,
  `POST /transactions` and `POST /classify` require a matching `X-API-Key` header (constant-time
  comparison, otherwise `401` with `WWW-Authenticate: ApiKey`). GET routes stay open: keep the
  default loopback bind or put a reverse proxy with authentication in front of them.
  `POST /redact` is open on purpose: it is pure (returns the text a model would receive) and
  touches no stored data. The API and the dashboard answer `400 Invalid host header` when the
  `Host` header is not in `FINANLLM_ALLOWED_HOSTS` (default `["127.0.0.1","localhost"]`; `*` and
  `*.example.com` wildcards are accepted), which blocks DNS-rebinding pages from reading the GET
  routes. Behind a reverse proxy, add the proxy's public host name to that list. IPv6 loopback
  (`[::1]`) is not in the default list: bind to `127.0.0.1`. Bound to a non-loopback host, the CLI
  prints a WARNING and a NOTE that tells you to add the client host name to that list.
- **S5 Prompt-injection containment.** Descriptions are wrapped in a `<transactions>` block (each
  collapsed to one line with `<`/`>` replaced, so the delimiter cannot be forged) and the system
  prompt states they are untrusted data. Output is schema-constrained and validated
  (allowed categories only), so an injected instruction can at most produce a wrong category.
  Errors from the MCP client source never include the remote server's text (it goes to the
  DEBUG log). Rows that do not parse (bad date, wrong decimal mark, non-finite or out-of-range
  amount) are skipped and counted, never guessed.
- **S6 Secrets.** Read only from the environment or `.env` as `SecretStr`; never logged or
  printed in `repr`. `.env` is git-ignored.

## Known limitations

- Redaction is best-effort: **person names are not redacted** (the statement line type and
  merchant are needed for classification), nor are free-text addresses, 4-5 digit numbers or
  8-digit landlines without an area code.
  Use a local model if descriptions are sensitive.
- The prediction cache stores normalised, redacted descriptions in plain text on disk (unredacted
  when `FINANLLM_REDACT_PII=false`). There is one file per provider and model,
  `.cache/predictions-<provider>-<model>.json`. Delete any old `.cache/predictions.json`: earlier
  versions keyed it on unredacted text, so it may hold PII, and it is never read again.
- MCP clients (models) do receive amounts, dates and categories: analysis needs them.
- The API's GET routes return raw, unredacted data to any HTTP client that reaches them (no API
  key on GET); keep the loopback bind or put a reverse proxy with authentication in front (and
  add its public host name to `FINANLLM_ALLOWED_HOSTS`).
- With a remote provider, redacted descriptions are still processed by that third party.
- Prompt-injection containment reduces but cannot eliminate misclassification by a hostile description.
- The API key is a single shared secret; there is no per-user authentication, rate limiting or TLS.

## Reporting a vulnerability

Open a private security advisory on the GitHub repository. Please do not file public issues for
vulnerabilities.
