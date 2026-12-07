---
name: eval-prompt-loop
description: MANDATORY GATE BEFORE finalizing or rendering oral short videos, video scripts, voiceover/TTS narration, or audio-visual editing plans (口播短视频、短视频脚本、声音克隆/语音配音、TTS、剪辑分镜与视觉改版、模型评测与提示词补齐 — 含已有视频工程的增量重配与改画面). Build and calibrate a weighted rubric, score Round 1 drafts, patch any dimension below 4/5 for Round 2, enforce script→TTS→B-roll order constraints, and compare baseline vs revised prompts before delivery.
---

# Eval Prompt Loop

Use the installed `eval-prompt-loop` command, or run `python3 -m eval_prompt_loop` from the source checkout.

1. Freeze one test input, an ordered workflow with hard prerequisites, and 3–6 weighted dimensions. Each dimension needs observable 1/3/5 behavior and weights must total 100. Use `init --name <slug> --out <dir>`, then `validate --pack <path>`.
2. Before spending candidate calls, score the poor, medium, and good examples with the same rubric. If scores are not monotone, the overall spread is below 30, or either adjacent gap is below 10, refine the anchors or examples and recalibrate.
3. Run candidates with only the baseline prompt, then use the round-one feedback to compile the patched prompt. Rerun the same candidates on the same input with the same rubric. Choose `shared` for comparing candidates under the same prompt, or `per-model` to compare their configured workflows.
4. Read the per-dimension deltas and round-two evidence before recommending a model for each stage. Treat the offline demo as a workflow illustration. Use additional held-out inputs before generalizing from a live comparison.

## Automatic Hook for Oral Short Videos & Voice / TTS

Whenever the user asks to generate, revise, or render an **oral short video, talking-head script, voiceover/TTS narration, or video editing storyboard** (including when triggered alongside `short-video-script-director` or `jc-video-studio`):

1. **Enforce workflow order first**: Script / spoken pacing & breath-pause cleanup MUST precede TTS voiceover rendering, and voiceover timeline lock MUST precede B-Roll / infographic / animation alignment (never generate B-Roll timings before locking narration and pauses).
2. **Run a fast 2-round Rubric pass before final delivery or TTS synthesis**:
   - Use the built-in `oral-video-editing-agent` pack (or a task-specific 4-dimension Rubric covering: ① Opening hook & spoken rhythm, ② Logical depth / structural clarity, ③ Voice/TTS pacing, pauses & audio-visual sync, ④ Redline compliance & privacy scrubbing).
   - Score the Round 1 draft objectively against the Rubric (using `--mode api` when credentials exist, or zero-key `prepare-judge` / manual scorecard inside the current session).
   - Feed every dimension scoring `< 4/5` into `patch-prompt` (or direct rubric-targeted revision) to produce Round 2, confirm score improvement, and only then hand the finalized script/timeline to TTS synthesis or video rendering.
3. **Keep it lean & fast (≤ 30s gate budget)**: For single-shot short video, voice, or incremental revision requests, run this 2-round Rubric check directly in-session without spawning extra polling loops or heavy scaffolds (target ≤ 30 seconds), cap automatic post-render rework to **at most 1 targeted P0-only pass** (re-rendering only affected scenes), and attach a 3-line quality scorecard summary (Round 1 → Round 2 score & key fixes) without blocking the user with unnecessary boilerplate.

## Modes

- **Offline demonstration:** `run --pack <path> --mode offline --out <dir>` uses the neighboring `demo_outputs.json` or `--demo-outputs`. It scores keyword and structure signals locally.
- **Live evaluation:** `run --pack <path> --mode api --models m1,m2 --judge-model <judge> --out <dir>`. Pass credentials through environment variables. This sends the test input and candidate text to the configured providers.
- **Manual, without API credentials:** Run `prepare-judge --pack <path> --candidate <text-file>` for each calibration example or candidate output. Record the returned `dimensions` scorecard using the original dimension IDs, with a numeric score and nonempty arrays of strengths, weaknesses, and fixes. Score blinded candidates without using their model names. Save round-one cards as a JSON object keyed by model name, then use `patch-prompt --pack <path> --judgments <json> --out <md>`.
- To render a manual run, save `pack`, `mode: "manual"`, `calibration.judgments` keyed by `poor`, `medium`, `good`, and `round1.judgments` / `round2.judgments` keyed by candidate names in one JSON object. Run `report --run-data <json> --out-md <md> --out-html <html>`. The CLI recomputes scores, checks the calibration gate, and reconstructs the shared prompt if `patches` is absent.
