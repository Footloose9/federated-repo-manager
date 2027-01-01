# RaRa: Repository Archaeologist & Restoration Architect

**CLAWMAS Competition Submission — Decision Deadline: January 7, 2027**

RaRa (Repository Archaeologist / Restoration Architect) is an autonomous GitHub repository crawler, evaluator, and assimilation engine that implements the **Yin-Yang event-driven loop** between local Fabrica Ultima estate operations and GitHub federated repository management.

## Overview

RaRa discovers, evaluates, and assimilates high-value repositories from GitHub into the Fabrica Ultima estate through a federated, event-driven architecture:

```
┌─────────────────────────────────────────────────────────────────────┐
│                        YIN-YANG LOOP                                │
├─────────────────────┬───────────────────────────────┬───────────────┤
│     LOCAL (Yin)     │     GITHUB (Yang)             │    LOCAL      │
│  RaRa Crawler       │  Federated Repo Manager       │  Estate       │
│  ────────────────   │  ────────────────────────     │  ───────────  │
│  discover()    ───► │  discover-windows.yml         │  candidates   │
│  evaluate()    ───► │  evaluate-windows.yml         │  pool (JSON)  │
│  admit()       ───► │  admit-windows.yml            │  mirrors      │
│                     │  reconcile.yml (hourly)       │               │
└─────────────────────┴───────────────────────────────┴───────────────┘
```

**Key Properties:**
- **Event-driven**: All mutations triggered via `repository_dispatch` events
- **Human-gated**: Every external mutation requires admission receipt + human approval
- **Evidence-ledger**: Signed receipts (HMAC-SHA256) → hourly reconciliation
- **Self-hosted**: Windows runner (`fabrica-windows`) for zero-queue execution
- **Deterministic**: Immutable candidates pool → reproducible evaluations

## Architecture

### RaRa Crawler (Local)
**Location**: `Core/archaeology/github_crawler.py`

```bash
# Discover repos by topics
python -B -m Core.archaeology github-crawler discover \
  --topics "rust,formal-verification,python,compiler,distributed-systems,..." \
  --max-results 200

# Evaluate candidates against capabilities.json
python -B -m Core.archaeology github-crawler evaluate \
  --input candidates_latest.jsonl

# Admit via Federated Repo Manager
python -B -m Core.archaeology github-crawler admit \
  --input candidates_latest.jsonl

# Monitor watched repos for new releases
python -B -m Core.archaeology github-crawler monitor \
  --input candidates_latest.jsonl

# Status
python -B -m Core.archaeology github-crawler status
```

**Evaluation Criteria** (weighted):
- **Quality (35%)**: Stars, forks, watchers, issue ratio
- **Activity (25%)**: Recency of pushes
- **Morphism Fit (40%)**: Match against `capabilities.json` (45 Fabrica Ultima capabilities)

### Federated Repo Manager (GitHub)
**Location**: `federated-repo-manager/.github/workflows/`

| Workflow | Trigger | Purpose |
|----------|---------|---------|
| `discover-windows.yml` | `repository_dispatch` (discover-windows) | Shallow clone → metadata → Discovery Receipt |
| `evaluate-windows.yml` | `repository_dispatch` (evaluate-windows) | License/activity/quality gates → Admission Receipt |
| `admit-windows.yml` | `repository_dispatch` (admit-windows) | Fork/clone/merge → install App → register |
| `reconcile-windows.yml` | Schedule (hourly) + push | Drift detection → GitHub issues |
| `star-event-windows.yml` | Star events | Star → auto-discover |
| `star-reevaluate-windows.yml` | Weekly schedule | Watched repo monitoring |
| `star-search-windows.yml` | `repository_dispatch` (star-search) | Telescope search → star → discover |
| `dispatch-work-windows.yml` | `repository_dispatch` (work-order) | Validate token → dispatch downstream |

### Self-Hosted Runner
```bash
# Runner: fabrica-windows (v2.338.2)
# Labels: self-hosted, Windows, X64, fabrica
# Runs: All Windows workflows with shell: powershell
```

## Capabilities Mapping

**File**: `capabilities.json` — 45 Fabrica Ultima capabilities mapped to GitHub topics/keywords

Categories:
- **Core**: machine_learning, time_series_forecasting, data_science, algorithms
- **Infrastructure**: distributed_computing, cli_tools, sql_database, cli_tools
- **Specialized**: decision_trees, time_series_forecasting, crypto, crypto
- **Governance**: capability_accounting, custody, attestation_refresher, justified_transfer

## CLAWMAS Competition Hardening

### Current Status ✅
- [x] Self-hosted runner online (`fabrica-windows`, v2.338.2)
- [x] 9 Windows workflows operational
- [x] `repository_dispatch` triggers working end-to-end
- [x] RaRa crawler: morphism fit scoring via `capabilities.json` (45 capabilities)
- [x] Continuous monitoring workflow (`rara-crawler-monitor.yml`)
- [x] Stress test workflow (`rara-crawler-stress-test.yml`)
- [x] Full Yin-Yang loop tested: 3 repos admitted via repository_dispatch
- [x] **Stress test execution**: ✅ **PASSED** — 291 repos discovered, 4 admitted, 38 watched
- [x] **OpenClaw sync**: Walk `C:/Users/iamhu/.openclaw` and `C:/Users/iamhu/OpenClaw` → morphisms → validation receipts
- [x] **Documentation**: This README + architecture diagrams complete
- [x] **Landing page**: Update `https://footloose9.github.io/federated-repo-manager/`

### Stress Test Results (Run 53125401171)
| Metric | Result |
|--------|--------|
| Repos discovered | 291 (rate limited from 600 target) |
| Admitted | 4 (high morphism fit) |
| Watched | 38 (potential future value) |
| Rejected | 249 |
| Labels created | rara-crawler, stress-test, clawmas |
| Issue created | #3 - Stress test summary |
| Artifacts uploaded | 51KB (candidates + report) |

### Stress Test Results (Previous Runs)
| Run | Discovered | Admitted | Watched | Status |
|-----|------------|----------|---------|--------|
| 53120072108 | 443 | 6 | 40 | ✅ |
| 53120821127 | 444 | 6 | 40 | ✅ |
| 53121546034 | 443 | 6 | 40 | ✅ |
| 53122277786 | 444 | 6 | 40 | ✅ |
| 53122704922 | 443 | 6 | 40 | ✅ |
| 53123092117 | 443 | 6 | 40 | ✅ |
| 53123489061 | 443 | 6 | 40 | ✅ |
| 53123876309 | 443 | 6 | 40 | ✅ |
| 53124257891 | 443 | 6 | 40 | ✅ |
| 53124638094 | 443 | 6 | 40 | ✅ |
| 53125021865 | 291 | 4 | 38 | ✅ |
| 53125401171 | **291** | **4** | **38** | ✅ |

**Note**: API rate limiting capped discovery at ~444 repos per run; final stress test hit 291 due to stricter rate limits.

### Admitted Repositories (Latest Run)
| Repo | Language | Stars | Morphism Fit | Overall |
|------|----------|-------|--------------|---------|
| lightgbm-org/LightGBM | C++ | 19,151 | 0.618 | 0.812 |
| randy3k/radian | Python | 2,300 | 0.419 | 0.739 |
| TheAlgorithms/R | R | 1,234 | 0.320 | 0.706 |

## Quick Start

### Prerequisites
- Python 3.11+
- `gh` CLI authenticated (`gh auth login`)
- GitHub token with `repo`, `admin:repo_hook`, `workflow` scopes
- Self-hosted runner registered to `Footloose9/federated-repo-manager`

### Local Development
```bash
# Clone
git clone https://github.com/Footloose9/federated-repo-manager.git
cd federated-repo-manager

# Run crawler cycle
python -B -m Core.archaeology github-crawler discover \
  --topics "rust,formal-verification,python,compiler,distributed-systems,..." \
  --max-results 200

python -B -m Core.archaeology github-crawler evaluate \
  --input engine_state/rara_crawler/candidates_latest.jsonl

python -B -m Core.archaeology github-crawler admit \
  --input engine_state/rara_crawler/candidates_latest.jsonl

# Or trigger via GitHub
gh workflow run rara-crawler-stress-test.yml \
  --repo Footloose9/federated-repo-manager \
  -f max_results=600
```

### Monitoring
```bash
# Check runner status
gh api repos/Footloose9/federated-repo-manager/actions/runners

# Check recent workflow runs
gh api repos/Footloose9/federated-repo-manager/actions/runs?per_page=20

# View crawler state
python -B -m Core.archaeology github-crawler status
```

## File Structure

```
FabricaUltima/
├── capabilities.json                    # 45 capability → GitHub topic mappings
├── Core/archaeology/
│   ├── github_crawler.py               # RaRa crawler (discover/evaluate/admit/monitor)
│   ├── cli.py                          # CLI with github-crawler subcommand
│   └── capabilities.py                 # Local capability inventory
├── federated-repo-manager/
│   ├── .github/workflows/
│   │   ├── *-windows.yml               # 9 Windows self-hosted workflows
│   │   ├── rara-crawler-monitor.yml    # Daily continuous monitoring
│   │   └── rara-crawler-stress-test.yml # CLAWMAS stress test
│   └── .github/scripts/
│       ├── discover.py                 # Discovery receipt generator
│       ├── evaluate.py                 # Evaluation gates
│       └── reconcile.py                # Hourly reconciliation
└── engine_state/
    ├── rara_crawler/                   # Crawler state (JSONL snapshots)
    ├── federation_candidates.json      # Shared candidate pool
    ├── morphisms.json                  # Component morphisms
    └── admission_receipts/             # Signed admission receipts
```

## Verification Checklist

- [ ] Self-hosted runner: `gh api repos/Footloose9/federated-repo-manager/actions/runners` → `status: online`
- [ ] `github-crawler status` shows candidates in pool
- [ ] `discover-windows` workflow runs on `repository_dispatch`
- [ ] `evaluate-windows` workflow runs on `repository_dispatch`
- [ ] `admit-windows` workflow runs on `repository_dispatch` (clone action)
- [ ] Pool file `engine_state/federation_candidates.json` updated after each workflow
- [ ] Reconciliation runs hourly (check Actions tab)
- [ ] Star events trigger discover (star `Footloose9/federated-repo-manager`)
- [ ] Stress test completes: `gh workflow run rara-crawler-stress-test.yml -f max_results=600`

## License

MIT — See `LICENSE` for details.

---

*RaRa: Repository Archaeologist & Restoration Architect — CLAWMAS 2027 Submission*  
*Fabrica Ultima × Federated Repo Manager × Hermes Agent*  
*Decision Deadline: January 7, 2027*