# `eval-prompt-loop` — Product & Engineering Specification (MVP v1.0)

> Target repository: `/Users/taobinxian/开发/gitRepo/eval-prompt-loop`  
> Stack: Pure Python `>= 3.10` standard library (zero mandatory third-party runtime dependencies), universal `SKILL.md`, 100% offline standalone HTML report.  
> Isolation: Generic developer/creator productivity tool — zero company-specific (`S1`) bindings, zero hardcoded secrets (`S0`), Git author identity `taobinxian <taobinxian@users.noreply.github.com>`.

---

## 1. Core Goal & Methodology

Operationalize the 3-step **Evaluation-Driven Prompt Completion & Multi-Model Agent Team** methodology into a reusable local CLI + cross-agent Skill:

1. **Step 1 — Rubric + Workflow Definition**: Turn a vague prompt into an explicit ordered `workflow_steps` checklist, hard order constraints, and weighted multi-dimensional `dimensions` (with concrete 1/3/5-point behavioral anchors).
2. **Step 2 — Rubric Calibration Gate (`poor` / `medium` / `good`)**: Test the Rubric itself against 3 labeled reference samples before evaluating models. Verify monotonic ordering (`good > medium > poor`), minimum score spread, and non-empty per-dimension reasoning. If spread collapses, emit concrete rubric-refinement diagnostics.
3. **Step 3 — Two-Round Controlled Experiment + Prompt Completion**:
   - **Round 1 (Blind Baseline)**: Run candidate models on the same `sample_input` using ONLY the vague `baseline_prompt`. Score with the calibrated Rubric to surface exact weak dimensions and failure rationales.
   - **Prompt Patcher**: Compile ordered `workflow_steps`, anti-mistake constraints, and highest-impact Round 1 deficit fixes into an upgraded `v2_prompt` (supporting both shared upgraded prompt and per-model targeted prompt patch).
   - **Round 2 (Patched Re-Test)**: Re-run the exact same models on the same `sample_input` with the patched prompt and score with the **exact same Rubric**.
4. **Step 4 — Capability Matrix, Agent Team Routing & Standalone Report**:
   - Quantify Round 1 → Round 2 delta (`+Δ`) per model and per dimension (distinguishing prompt-fixable gaps from model ceilings).
   - Recommend the optimal **Multi-Model Agent Team** mapping each workflow stage to the strongest candidate model.
   - Render both `report.md` and a 100% offline interactive `report.html` (light/dark toggle, zero external CDN).

---

## 2. Repository Layout

```text
eval-prompt-loop/
├── pyproject.toml
├── LICENSE                          # MIT
├── README.md                        # Chinese-first clear quickstart + English summary
├── SKILL.md                         # Universal skill for Claude Code / Codex / Cursor / Antigravity
├── install.sh                       # Copies SKILL.md to detected agent skill dirs + installs CLI
├── .gitignore                       # Ignores __pycache__, .verification/, runs/, *.egg-info
├── docs/
│   └── SPEC.md                      # This spec
├── eval_prompt_loop/
│   ├── __init__.py
│   ├── __main__.py
│   ├── schema.py                    # Dataclasses + strict validation for Pack, Rubric, Judgment, RunResult
│   ├── redactor.py                  # Scrubs common API keys/tokens/IPs before persisting artifacts
│   ├── llm_client.py                # Stdlib OpenAI-compatible /chat/completions client (env-only auth, retry/timeout, strict JSON extraction)
│   ├── evaluator.py                 # Dual-mode judge: API judge + deterministic offline rule-based judge + manual JSON judgment ingestion
│   ├── calibrator.py                # 3-tier (poor/medium/good) rubric calibration + spread diagnostics
│   ├── prompt_patcher.py            # Deterministic + LLM-assisted prompt completion generator with before/after diff summary
│   ├── experiment.py                # Round 1 vs Round 2 orchestrator, concurrent model runner, Agent Team router
│   ├── reporter.py                  # Generates Markdown report + 100% offline interactive HTML report (light/dark)
│   └── cli.py                       # Clean subcommands
├── packs/
│   ├── oral-video-editing-agent/
│   │   ├── pack.json                # Complete oral-video editing/storyboard Rubric + Workflow + poor/medium/good calibration samples
│   │   └── demo_outputs.json        # Realistic 3-model Round 1 & Round 2 offline fixture outputs for instant zero-key demo
│   └── tech-spec-and-review-agent/
│       ├── pack.json                # Complete technical spec & architecture review Rubric + Workflow + poor/medium/good samples
│       └── demo_outputs.json        # Realistic 3-model Round 1 & Round 2 offline fixture outputs
└── tests/
    └── test_eval_prompt_loop.py     # Unit + end-to-end CLI integration tests
```

---

## 3. Data Contracts & Rules

### 3.1 `pack.json` Contract
- `pack_id`: slug string
- `title`, `description`
- `baseline_prompt`: short vague baseline prompt for Round 1
- `sample_input`: concrete test input payload
- `workflow_steps`: ordered list of `{ step_id, order, name, must_precede?: string[], description }`
- `hard_constraints`: list of explicit "must never violate" rules (e.g. "不得先做 B-Roll 动效再剪气口")
- `dimensions`: list of 3–6 items:
  - `id`, `name`, `weight` (positive int; validator ensures total weight == 100)
  - `workflow_stage`: which workflow step this dimension maps to (used for Agent Team stage routing)
  - `max_score`: default `5`
  - `anchors`: `{ "1": "...", "3": "...", "5": "..." }` (all three required and non-empty)
  - `signals`: optional offline deterministic check hints (`required_keywords`, `forbidden_patterns`, `min_length`, `order_pairs`) so `--mode offline` produces realistic, non-trivial, differentiated scores for demos and CI tests
- `calibration_samples`: dict with exact keys `poor`, `medium`, `good`, each containing `{ label, content, expected_weak_dims?: string[] }`

### 3.2 Calibration Gate Rules (`calibrator.py`)
Normalized total score is `0..100` (weighted sum of `dimension_score / max_score * weight`).
Calibration **PASSES** if and only if:
1. `score(good) > score(medium) > score(poor)`
2. `score(good) - score(poor) >= min_spread` (default `30.0`)
3. `score(good) - score(medium) >= min_step` (default `10.0`) and `score(medium) - score(poor) >= min_step` (default `10.0`)
4. Every judged sample has non-empty per-dimension scores and rationale (`strengths` / `weaknesses` / `fix_suggestions`).

When calibration **FAILS**, output exact `failed_checks` + which dimensions had `< 1.0` point spread between `good` and `poor`, with actionable advice to refine those anchors.

### 3.3 Dual Execution Modes (`--mode`)
1. **`--mode offline`** (Zero API key required — instant demo & CI):
   - Uses deterministic signal/structure evaluator in `evaluator.py` (checks workflow step ordering, forbidden violations, concrete coverage signals, and structural completeness) against `calibration_samples` and `demo_outputs.json` (or user-supplied candidate output JSON).
2. **`--mode api`** (Live OpenAI-compatible API):
   - Reads `OPENAI_BASE_URL` (default `https://api.openai.com/v1`) and `OPENAI_API_KEY` (or per-model `base_url_env` / `api_key_env` in a models JSON config).
   - Fails loud with clear message if required env var is missing; never prints or writes API keys to logs/reports.
   - Calls candidate models concurrently (`ThreadPoolExecutor`, bounded workers) for Round 1 → Judge scores Round 1 → Prompt Patcher builds `v2_prompt` → Calls candidate models for Round 2 → Judge scores Round 2.
3. **`--mode manual`** (Zero-key interactive Agent workflow for `SKILL.md`):
   - `prepare-judge`: exports clean structured judge prompt + rubric bundle for the current chat AI to score;
   - `patch-prompt --judgments <file.json>`: builds `v2_prompt` directly from imported JSON scorecards;
   - `report --run-data <file.json>`: renders `report.md` and `report.html` directly from imported Round 1 + Round 2 JSON scorecards.

---

## 4. CLI Subcommands (`python3 -m eval_prompt_loop ...`)

1. `doctor`: Check Python version, built-in packs availability, and whether `OPENAI_API_KEY`/`OPENAI_BASE_URL` env vars are set (printing `SET`/`UNSET` only, NEVER printing key values).
2. `list-packs`: List built-in packs under `packs/`.
3. `init --name <slug> --out <dir>`: Scaffold a clean starter `pack.json` with comments/structure ready for a new user scenario.
4. `validate --pack <pack.json>`: Strictly validate schema, weights == 100, anchors, workflow steps, and 3 calibration samples.
5. `calibrate --pack <pack.json> --mode offline|api [--judge-model <m>] [--out <dir>]`: Run Step 2 calibration and write `calibration.json` + summary.
6. `run --pack <pack.json> --mode offline|api [--models m1,m2,m3] [--models-config <file.json>] [--judge-model <m>] [--demo-outputs <file.json>] [--patch-strategy shared|per-model] [--out <dir>]`:
   - Runs Calibration → Round 1 → Prompt Patch → Round 2 → Agent Team Routing → writes `run_result.json`, `patched_prompt.md`, `report.md`, and `report.html`.
7. `patch-prompt --pack <pack.json> --judgments <file.json> --out <file.md>`: Standalone prompt completion from manual/external JSON judgments.
8. `report --input <run_result.json> --out-md <report.md> --out-html <report.html>`: Regenerate Markdown and standalone HTML reports from saved run data.

---

## 5. Standalone HTML Report Design Bar (`report.html`)

- **100% offline self-contained** (no external fonts/CDNs/scripts), crisp editorial developer-tool styling (light default + dark mode toggle persisted in `localStorage`), WCAG AA contrast `>= 4.5:1`, minimum readable typography `>= 12px` for body / `>= 11px` for labels/badges, zero horizontal overflow from `390px` mobile to `1440px` desktop.
- Must clearly display:
  1. Header + pack metadata + Calibration Gate badge (`PASS` / `FAIL` with `poor / medium / good` score bar);
  2. Top KPI strip: Calibration Spread, Average Round 1 → Round 2 Gain (`+Δ`), Top Overall Model, Recommended Agent Team Stage Count;
  3. **Model × Dimension Matrix Table** showing Round 1, Round 2, and `+Δ` badges per model & dimension with visual score bars;
  4. **Recommended Multi-Model Agent Team Blueprint** (workflow step → winning model → score & rationale);
  5. **Prompt Evolution Diff Panel** (Baseline vague prompt vs Rubric-Patched `v2_prompt` + explicit list of deficits patched);
  6. Expandable per-model Round 1 / Round 2 judge feedback & rationale cards.

---

## 6. Verification & Acceptance Criteria

1. `python3 -m unittest discover -s tests -v`: Comprehensive tests covering:
   - Schema validation (valid packs + invalid weight sum / missing calibration tier / missing anchors)
   - Redactor scrubbing API keys, tokens, and IPv4 addresses
   - Calibration PASS on both built-in packs AND calibration FAIL when scores collapse (verifying refinement advice is generated)
   - Prompt Patcher injecting workflow order constraints and top Round 1 deficits
   - Full `run --mode offline` end-to-end on **both** `oral-video-editing-agent` and `tech-spec-and-review-agent` packs, asserting Round 2 average score > Round 1 average score and valid Agent Team routing
   - Mocked HTTP test for `llm_client.py` verifying `--mode api` request format, JSON parsing, env-only auth, and error handling (without hitting external network)
   - `patch-prompt` and `report` standalone CLI commands
2. Run `python3 -m eval_prompt_loop run --pack packs/oral-video-editing-agent/pack.json --mode offline --out .verification/demo-oral` to produce `.verification/demo-oral/report.html`.
3. Capture 3 real Chromium screenshots of `.verification/demo-oral/report.html` via `agent-browser` into `.verification/`:
   - `report-desktop-light.png` (`1440×900`)
   - `report-desktop-dark.png` (`1440×900`)
   - `report-mobile.png` (`390×844`)
   Confirm zero console errors and zero horizontal overflow on desktop and mobile.
4. Commit cleanly on local `main` in `/Users/taobinxian/开发/gitRepo/eval-prompt-loop` using author `taobinxian <taobinxian@users.noreply.github.com>` (do NOT push to remote, do NOT modify `~/.agents/skills/` until after visual QA sign-off). Report HEAD SHA, test summary, CLI demo output summary, and 3 screenshot paths in group chat.
