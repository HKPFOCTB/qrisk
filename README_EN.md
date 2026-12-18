# qrisk — On-Chain Quantum Risk Scanner (v0.4.0)

> **What it does:** feed in a BTC / ETH address, get a risk rating of its **public-key exposure surface** plus reproducible evidence.
> **Scope:** research & evaluation tool only — not an attack tool, not a security audit, and it makes no prediction about when quantum attacks will arrive.

[中文文档](README.md) · [Sample report](examples/genesis_report.md) · [BTC exposure survey](REPORT_EN.md)

## The problem it answers

Once a sufficiently large, fault-tolerant quantum computer exists, Shor's algorithm can derive an ECDSA private key from a **public secp256k1 public key**. The precondition is that **the public key is already exposed**.

- **BTC**
  - P2PK: the public key is written directly into the output script.
  - P2PKH / P2WPKH: the public key is revealed in `scriptSig` / `witness` when a UTXO is spent.
  - P2TR: the output holds a **tweaked x-only key**, a different model from a raw public key — not directly equivalent to a key Shor can attack as-is.
- **ETH (EOA)**
  - The address is `keccak256(pubkey)[12:]` (Ethereum uses Keccak, not standard SHA-3); the hash alone does not leak the key.
  - On-chain transaction signatures and off-chain message signatures can both recover the full public key via `ecrecover`.

qrisk answers: does this address still hold funds? Is the public key already on-chain? In which transaction was it exposed?

## Screenshots

![BTC P2TR scan](figures/terminal_btc.png)

![ETH EOA scan](figures/terminal_eth.png)

Local web demo (`qrisk web`, 127.0.0.1 only):

![Local web demo](figures/web_demo.png)

## Quick start

```bash
pip install -r requirements.txt

# chain type is auto-detected
python3 -m qrisk 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa
python3 -m qrisk 0xd8dA6BF26964aF9D7eEd9e03E53415D37aA96045

# export a Markdown report
python3 -m qrisk bc1pge0tgdp5c... --md report.md

# JSON output for batch scripts
python3 -m qrisk <address> --json

# local web demo (127.0.0.1 only; install extras first: pip install -r requirements-web.txt)
python3 -m qrisk web

# ETH: known off-chain message signature (EIP-191/712) → medium-risk hint
python3 -m qrisk <eth-address> --offchain-sig-hint
```

Options:

| Flag | Purpose |
| --- | --- |
| `--chain btc\|eth` | Force chain type (default: auto-detect) |
| `--rpc URL` / `--esplora URL` | Custom data-source endpoints |
| `--timeout seconds` | Per-request timeout (default 25) |
| `--max-tx N` | Max transactions to scan (default 300) |
| `--offchain-sig-hint` | ETH: declare a known off-chain message signature → medium-risk hint |
| `--no-cache` | Disable caching |
| `--cache-ttl N` | Cache TTL in seconds (default 300) |
| `--cache-size N` | Max cache entries (default 512) |
| `--cache-stats` | Print cache hit stats to stderr |
| `--persist-cache` | Enable an on-disk persistent cache (reused across processes) |
| `--cache-db PATH` | Cache database path (default under `~/.cache/qrisk/`) |
| `--cache-backend sqlite\|duckdb` | Persistent-cache backend (default `sqlite`) |
| `--verbose` / `--quiet` | Debug logging / silent mode (mutually exclusive; logs go to stderr, never polluting the report) |

**Address validation**: ETH addresses are checked as `0x` + 40 hex digits; BTC addresses pass Base58Check checksum / Bech32 checksum verification. Unrecognized types are rejected upfront (exit code 2).

**Cache**: by default a process-local LRU + TTL cache (300 s / 512 entries, tunable via `--cache-ttl` / `--cache-size`) avoids repeated on-chain requests. `--persist-cache` switches to an on-disk cache with identical LRU + TTL semantics backed by SQLite, reused across processes and runs; batch jobs and single-address scans share the same database. Default path `~/.cache/qrisk/qrisk-cache.sqlite3`, override with `--cache-db`.

**DuckDB is optional**: `--cache-backend duckdb` requires `pip install duckdb` first. **If it is not installed, qrisk does NOT abort** — it prints a warning to stderr and automatically falls back to SQLite, so the scan continues (`downgraded: true` in stats). The default `.duckdb` path is switched to `.sqlite3` too, to avoid confusion.

**Stats semantics**: `--cache-stats` prints unified fields — `backend` (`memory` or `persistent:sqlite/duckdb`), `entries`, `hits`, `misses` (all misses, including expirations), `expired` (of which expired), `evictions` (LRU evictions), `hit_rate`. Persistent caches also report `db_path` and `downgraded`. `--no-cache` disables all caching. The cache stores only public on-chain responses (JSON) — never private keys or local state.

**Clearing the cache**: `qrisk cache clear` deletes the current backend's default cache file; `qrisk cache clear --cache-db PATH` deletes a specific file; `qrisk cache clear --all` deletes both default files (sqlite and duckdb). This subcommand only removes local cache files and does not trigger a scan.

**Reproducible deps**: `requirements.txt` uses version ranges (quick install); for an exact environment use `requirements-lock.txt` (27 pinned packages incl. transitive deps) — see the file header.

## Configuration (v0.3)

`qrisk/config.py` moves the previously hard-coded timeouts, rate limits, data-source lists and cache settings into configuration. Load order: **built-in defaults → `./qrisk.toml` → `QRISK_*` environment variables**. With no config present, behaviour is identical to v0.2.

```bash
qrisk config show                          # effective config + origin (default / file / env)
qrisk config show --json
qrisk config show --config qrisk.toml.example
python3 -m qrisk <address> --config ./qrisk.toml
```

Full example: [`qrisk.toml.example`](qrisk.toml.example) (**not loaded automatically** — copy it to `./qrisk.toml`, or point `--config` / `QRISK_CONFIG` at it):

```toml
[sources]
esplora = ["https://blockstream.info/api", "https://mempool.space/api"]
evm_rpc = ["https://ethereum-rpc.publicnode.com"]
blockchair = "https://api.blockchair.com/ethereum/transactions"
self_hosted_esplora = []        # self-hosted nodes (explicit opt-in, highest priority)

[network]
timeout = 25
retries = 0

[batch]
workers = 2
delay = 0.5

[web]
rate_limit_enabled = true       # separate switch, on by default
min_interval = 1.0

[cache]
ttl = 300
size = 512

[features]
multi_source = false            # multi-source / cross-check explicit opt-in
```

Environment overrides: `QRISK_ESPLORA`, `QRISK_EVM_RPC`, `QRISK_BLOCKCHAIR`, `QRISK_SELF_HOSTED_ESPLORA`, `QRISK_SELF_HOSTED_EVM_RPC`, `QRISK_BITCOIN_RPC`, `QRISK_TIMEOUT`, `QRISK_RETRIES`, `QRISK_BATCH_WORKERS`, `QRISK_BATCH_DELAY`, `QRISK_WEB_RATE_LIMIT`, `QRISK_WEB_MIN_INTERVAL`, `QRISK_CACHE_TTL`, `QRISK_CACHE_SIZE`, `QRISK_MULTI_SOURCE`. Lists are comma-separated; booleans accept `1/0/true/false`. Invalid config produces a clear error (exit code 2); unknown keys are never silently ignored.

> **Risk notice:** adding an endpoint sends scan requests to a third-party node — check its terms and data trustworthiness yourself. `features.multi_source` is off by default; only then are health probes, failover and cross-checks enabled. The config file **enables no disk persistence** — cache on disk still needs `--persist-cache`, and batch state files need `--state` / `--resume`. Public nodes may lag or disagree; confirm results against a self-hosted full-node index.

## Risk levels

| Level | Rule |
| --- | --- |
| 🔴 High | Public key exposed **and** the address currently holds funds. Under a future Q-Day, this address is a Shor candidate. |
| 🟡 Medium | Indirect exposure path (historically exposed but zero balance, P2SH nesting, off-chain message signatures, etc.); higher uncertainty. |
| 🟢 Low | Only a hash commitment is on-chain, no evidence of public-key exposure (e.g. never-spent P2PKH/P2WPKH); not in Shor's direct attack surface. Hashing is affected by Grover's speedup but remains infeasible today. |
| ⚪ Unknown | Data source truncated, transaction list incomplete, or insufficient evidence for a reliable judgment. |

**Important:** the rating describes the **exposure surface**, not the probability of attack. A historically exposed address with zero balance is not marked high-risk. **Public-key exposure ≠ private-key theft** — it only places the address in the candidate pool for future quantum attacks.

## Confidence & evidence weight (v0.2)

The risk level answers "what is it"; **confidence** answers "how reliable is this judgment". Each result also carries an assessment from `qrisk/confidence.py`, shown in the terminal report, the `confidence` field of `--json`, the Markdown report, and the `confidence` / `confidence_note` columns of batch CSV.

- **Confidence levels**: `high` / `medium` / `low` / `unknown`.
- **Evidence weight by source**: `onchain_verified` (direct on-chain evidence, hash160/keccak-checked, high), `onchain_unverified` (failed check, low), `statistical` (protocol-level full-stat inference such as spent_txo_count, medium), `indirect` (P2SH / contract / off-chain signature, medium).
- **Uncertainty sources** are listed separately: transaction truncation, third-party index (Blockchair), stale public RPC, off-chain signature blind spots.

> **Red line**: confidence **does not change the risk level** and does not mean the asset is "safe" — `high` only means the evidence is strong, not that it won't be attacked; `unknown` means neither safe nor exposed. This module is explanatory only and does not touch `risk.py`.

## Post-quantum migration guidance (v0.2)

Every scan result carries one or more **migration tips** (`qrisk/migration.py`), bound by "risk level × chain × address type". They appear in the terminal report, the `migration_tips` field of `--json`, the Markdown report, and the `migration_tips` column of batch CSV.

Tips have four priority levels: `now`, `plan`, `watch`, `info`. Topics include crypto agility, BTC consensus-layer quantum-resistant address schemes and address reuse, the specifics of P2TR tweaked public keys, ETH account abstraction and upgradeable validators, and off-chain signature exposure.

> **Red line**: tips are **research directions and a discussion checklist only** — no Q-Day prediction, no absolute-safety claim, no transfer or asset-disposal steps. PQC algorithms carry their own cryptographic-assumption risk. Any decision is the user's own responsibility. This module does not change any risk-judgment logic.

## Risk model & how it works

### BTC path

1. Fetch balance, UTXOs and full address stats (`spent_txo_count`, etc.) via the Esplora API.
2. Walk recent transactions:
   - **Input**: when spending this address's UTXO, extract the public key from witness / scriptSig and verify `hash160`.
   - **Output**: detect P2PK / P2TR public-key-bearing outputs.
3. Classify using both **exposure evidence** and **current balance**, to avoid flagging empty addresses.
4. **P2TR rigor**: the output encodes a tweaked x-only key `Q = P + H(P||m)G`, which is ≠ the original master public key and is not a "raw key" directly fed to Shor; but under key-path spending, solving Q's discrete log yields the spending key, so it is still counted as high-risk, with the distinction documented.
5. **Evidence completeness**: when the data source truncates the transaction list (`evidence_incomplete=true`), low/medium ratings derived from "no evidence found" are **downgraded to Unknown**; high ratings based on full stats or verified keys are unaffected.

### ETH path

1. Fetch on-chain transactions sent by the EOA (Blockchair).
2. Via RPC, read signature `v/r/s`, rebuild the signing payload, recover and verify the public key.
3. Off-chain message signatures (`ecrecover`, EIP-191/712) also leak the public key — flagged as a medium-risk hint via `--offchain-sig-hint`.
4. Contract accounts (CA) don't use ECDSA signing and are not applicable to this model; EIP-7702 delegated accounts are still EOAs and are evaluated as such.

### Why an unspent P2PKH is low-risk

The address stores a hash of the public key. Grover's algorithm gives a square-root speedup, but cracking cost remains extremely high; without a public key, Shor's precondition is not met.

## Data sources & limitations

| Chain | Source | Limitation |
| --- | --- | --- |
| BTC | Blockstream Esplora public API | Free tier caps returned transactions; batch scans may truncate evidence |
| ETH | Standard JSON-RPC for balance / code / signature recovery; Blockchair index for transaction enumeration | Rate limits; cached nodes may return stale data |

> **On "ETH uses standard RPC"**: Ethereum JSON-RPC has no method to *list all transactions sent by an address* (`eth_getTransactionByHash` only fetches by hash). Therefore qrisk uses Blockchair to obtain the transaction-hash list, while **public-key recovery and balance checks go entirely through standard RPC**. This is a protocol-level constraint, not an implementation choice; swapping in another index (Dune / self-hosted node) does not change the architecture.

All sources are public and read-only. The tool never stores private keys, constructs transactions, or broadcasts them. Results should be confirmed against a self-hosted full-node index. Full test cases and expected outcomes are in [TESTS.md](TESTS.md).

## Multi-source & cross-check (v0.3, explicit opt-in)

`qrisk/sources.py` wraps Esplora, EVM RPC, Blockchair and self-hosted Bitcoin Core RPC behind a common `DataSource` interface, managed by `EndpointPool`. **Off by default** (`[features].multi_source = true` or `QRISK_MULTI_SOURCE=1`); when off, the v0.2 single-source path is used verbatim.

When enabled:

- Health probes before scanning; 2 consecutive failures trip a 30 s circuit breaker; endpoints are ranked **self-hosted(3) > official index(2) > public third-party(1)**, with automatic failover;
- Key facts (balance, BTC spent / public-key exposure, ETH contract status) are cross-checked against one alternative source; disagreements go into `confidence.summary` / the CSV `confidence_note` and uncertainty sources, **never overriding the risk level**;
- If every candidate is down, `DataSourceUnavailableError` is raised: the CLI reports "data source unavailable" (exit 2), the web demo returns the uniform error JSON, and batch rows record an `error` — **no fabricated risk conclusion**.

> **Risk notice:** enabling this sends requests to more third-party nodes — check their terms. Public nodes may disagree due to reorgs or lag; multi-source improves **availability**, not accuracy. Confirm against a self-hosted full-node index. Self-hosted Bitcoin RPC currently only participates in probing and scoring; fact comparison stays with Esplora-compatible endpoints.

## Batch scanning (v0.2)

`scripts/batch_scan.py` reuses the single-address scanning logic for CSV batch jobs:

```bash
# input CSV needs an address / addr column (or just use the first column)
python3 scripts/batch_scan.py addresses.csv -o results.csv \
  --workers 2 --delay 0.5 --max-tx 100
```

| Flag | Purpose |
| --- | --- |
| `--workers N` | Concurrent threads (default 2, keep ≤ 3) |
| `--delay seconds` | Minimum request interval (default 0.5) to avoid 429s |
| `--max-tx N` | Max transactions per address (default 100) |
| `--cache-ttl` / `--cache-size` | Shared cache settings (reused across addresses) |
| `--persist-cache` / `--cache-db` / `--cache-backend` | On-disk cache (reused across batches; same flags as single-address mode) |

Persistent-cache example — two batches share one database, so repeated addresses make no new on-chain requests:

```bash
python3 scripts/batch_scan.py batch1.csv -o out1.csv --persist-cache
python3 scripts/batch_scan.py batch2.csv -o out2.csv --persist-cache
```

Output columns: `address, chain, address_type, risk, risk_label, has_balance, balance_desc, tx_scanned, evidence_incomplete, exposure_count, exposure_txids, notes, confidence, confidence_note, migration_tips, error, ruleset_version` (the last column was appended in v0.3; the original 16 are unchanged, so old scripts stay compatible). Progress/warnings go to stderr; a failing row is recorded in `error` without aborting the batch; all risk logic is reused from `scan_btc/scan_eth` with no duplication.

### v0.3 batch enhancements

The `qrisk batch` subcommand and `scripts/batch_scan.py` share the same `main` (same flags, same CSV structure):

```bash
qrisk batch addresses.csv -o results.csv --state results.state.json
qrisk batch addresses.csv -o results.csv --state results.state.json --resume \
  --summary summary.json --summary-md summary.md --failed-csv failed.csv
```

| Flag | Purpose |
| --- | --- |
| `--state PATH` | Resume state file (explicit opt-in; no state file is written without it) |
| `--resume` | Skip completed addresses; append to the output CSV without repeating the header |
| `--summary PATH` / `--summary-md PATH` | Aggregate statistics report (JSON / Markdown) |
| `--failed-csv PATH` | Separate `address,error` output for re-runs |
| `--log-file PATH` | Structured log (same as CLI / Web) |
| `--workers` / `--delay` | Override config `batch.workers` / `batch.delay` |

The aggregate report counts high/medium/low/unknown, confidence distribution, per-chain counts, errors and incomplete evidence; the denominator is successfully scanned addresses, UNKNOWN and errors are listed separately, and the numbers describe **this batch only, not the whole network**. A concurrency cap plus a global minimum interval avoids tripping upstream rate limiting; the state file is written atomically so an interrupted run can continue.

## Local web demo (v0.2)

`qrisk web` serves a single-page demo that **binds to 127.0.0.1 only**. Scans go through
the same CLI pipeline (validation → scanner → risk → confidence → migration), and the
returned JSON is byte-for-byte identical to `qrisk <address> --json` — both share
`report.result_payload()`.

```bash
pip install -r requirements-web.txt   # optional extras, only needed for the web demo
qrisk web                      # http://127.0.0.1:8000 by default
qrisk web --port 8765 --min-interval 1.5
```

| Flag | Purpose |
| --- | --- |
| `--port N` | Local port (default 8000) |
| `--min-interval seconds` | Minimum gap between scans (default 1.0; anti-misclick only) |
| `--timeout seconds` | Per-request upstream timeout (default 25) |
| `--max-tx N` | Max transactions scanned (default 300) |

There is exactly one endpoint: `POST /scan` with `{"address": "...", "chain": "auto"}`.
Errors are always `{"error": {"code", "message", "hint"}}` with codes
`invalid_address` (400), `rate_limited` (429), `scan_timeout` (504),
`scan_failed` (502), `internal_error` (500). Stack traces are never returned to the browser.

**Boundaries (enforced in code and stated on the page):**

- Local demo only — **no public deployment path**: host is hard-coded to `127.0.0.1` with no override;
- **No persistence**: process-local `MemoryCache` only, nothing written to disk, no address or result retention; the page uses no cookies or localStorage;
- **Persistent cache is deliberately not reused**: it would write address data to disk and contradict the "nothing is saved" promise, so the web layer always uses the in-memory cache;
- No high-concurrency design: a global minimum interval plus single-flight mutex, anti-misclick only;
- `/docs` and `/openapi.json` are disabled so it is not mistaken for an integrable public API.

> ⚠ Do not expose this service through a reverse proxy, port mapping or tunnel. Public
> deployment would require authentication, rate limiting, auditing and resource isolation
> that this repository does not provide — and is not recommended.

## Tests

Full cases, expected risk results and edge cases are in [TESTS.md](TESTS.md):

```bash
# Unit tests (148: 47 from v0.2 + 62 from v0.3 + 39 from v0.4; breakdown in TESTS.md)
python3 -m unittest discover -s tests -v
```

## SDK & audit-grade evidence package (v0.4)

Once installed, qrisk is usable as a library; the core layer is network-free and config-free:

```bash
pip install -e .        # 5 core deps; optional web: pip install -e ".[web]"
qrisk contract         # verify the SDK contract snapshot and the three versions
```

```python
from qrisk import api
info = api.validate_address("1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa")
payload = api.result_payload(api.scan_address(info.address))
print(api.versions())   # software_version / sdk_api_version / ruleset_version
```

See [SDK_SPEC.md](SDK_SPEC.md) for the interface contract. `qrisk.api` is the stable facade; `qrisk.core` is a reusable offline pure-function layer (risk / confidence / migration / payload). All native errors inherit `QRiskError` while keeping `ValueError` / `RuntimeError` compatibility. Three independent versions: `__version__` (software), `SDK_API_VERSION` (interface contract), `RULESET_VERSION` (rules).

**Audit package** (off by default, explicit opt-in):

```bash
qrisk 1A1zP1eP5QGefi2DMPTfTL5SLmv7DivfNa --audit-pack /path/to/pack.zip
```

The ZIP contains `manifest.json`, `result.json`, `evidence/`, `sources.json`, `HASHES.sha256` and `README.txt`; `result_hash` is computed from canonical JSON (excluding `scanned_at`) and `qrisk.auditpack.verify_audit_pack(path)` checks hash consistency. **"Reproducible" means *recomputable conclusion + verifiable evidence*, not identical reruns** — public-node lag/reorgs, balance changes and source switching all cause legitimate differences. The package carries the same disclaimer, contains no private keys / signatures / transaction construction, and is never uploaded; you manage retention and file permissions. The save notice goes to stderr so `--json --audit-pack` keeps stdout as pure JSON.

## Ruleset version & audit trail (v0.3)

`qrisk/ruleset.py` defines `RULESET_VERSION` (currently `0.3.1`), independent of the software version, bound to the three rule modules `risk.py` / `confidence.py` / `migration.py`. Terminal, Markdown, JSON and batch CSV all carry `ruleset_version`; the change log with BIP/EIP references and rationale is [`ruleset-changes.md`](ruleset-changes.md). Validate with `assert_ruleset_match(payload)`; a mismatch raises `RulesetMismatchError`.

> Any change to risk rules, confidence mapping or migration tips must bump the ruleset version, append a change-log row and update the unit-test assertion — so every report can be traced back to the rule set that produced it.

## Structured logging (v0.3)

`qrisk/slog.py` emits JSON Lines with `ts/level/event/address/source/...` at levels `debug/info/warning/error` (default `info`). **By default it writes nothing to the terminal and nothing to disk** — a normal scan produces zero extra output. `--verbose` enables debug and prints structured lines to stderr; `--log-file PATH` writes them to a file (supported by CLI, `qrisk web` and `qrisk batch`).

Events include `upstream_request_failed`, `upstream_rpc_failed`, `upstream_index_failed`, `scan_degraded_unknown`, `source_probe`, `source_degraded`, `address_validation_failed`, `cache_hit|miss|expired|set`, `batch_row_failed`, `web_scan_failed`, `web_unhandled`.

> **Risk notice:** `--log-file` writes addresses and endpoints to a local file — an explicit persistence switch, so manage permissions and retention yourself. Logs contain no private keys; the tool never constructs transactions. Web internal exceptions are only logged; the browser always receives the uniform error JSON.

## Disclaimer (red lines)

1. Academic & security research only; does not predict quantum timelines or imply imminent attacks.
2. No private-key custody, no automatic asset transfer.
3. Output is not a formal security audit and must not be the sole basis for asset decisions.
4. Post-quantum cryptography (PQC) also carries assumption risks — there is no absolute "quantum safety".
5. No use for attacks, theft, or asset hijacking.

## Open-data survey

A reproducible BTC exposure survey is included:

```bash
python3 scripts/survey_btc.py --blocks 15 --sample-size 150 --seed 42
python3 scripts/aggregate.py
```

Outputs: `data/btc_sample.csv`, `data/btc_summary.json`, `figures/*.png`, `REPORT.md` / `REPORT_EN.md`. See [RESEARCH_PLAN.md](RESEARCH_PLAN.md) for methodology.

## Roadmap

**v0.2.0 is released** — full changes in [CHANGELOG.md](CHANGELOG.md): CSV batch scanning,
SQLite / DuckDB persistent cache, post-quantum migration guidance, confidence & evidence
weighting, and the local web demo.

**v0.3.0 is released** (see [CHANGELOG.md](CHANGELOG.md)): config module, data-source refactor with multi-source cross-checks, batch resume & aggregate reports, ruleset version & audit trail, structured logging, and PQC address format recognition. Scope and trade-offs are recorded in [ROADMAP.md](ROADMAP.md) (now a delivery record).

**v0.4.0 is released** (see [CHANGELOG.md](CHANGELOG.md)): SDK stabilisation, contract snapshot, audit-grade evidence package, wheel static-page packaging. The implemented spec is [SDK_SPEC.md](SDK_SPEC.md) (S1–S5 all delivered).

**v0.5 and beyond (planning only, not implemented)**: private web deployment enhancements, extended risk dimensions, ecosystem directions — see [ROADMAP_NEXT.md](ROADMAP_NEXT.md). That document is a **planning draft**, not a description of shipped features.

## License

MIT
