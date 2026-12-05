# ADR 0005: A locally served open-weight model for the Copilot (optional)

Status: **Accepted, 5 December 2026** (proposed 4 December 2026; signed off by the owner on 5 December 2026). This settles requirement AI-10 (model provider and data residency): a self-hosted open-weight model on the same server as the API. A deployment may now switch it on by setting the two variables below; it stays off where they are not set, and then the Copilot answers from fixed rules alone, exactly as Copilot v1 (tech spec section 15). Before switching it on in a hosted environment, run the live-model suite there once (Consequences).

## Context
Copilot v1 is rule-based: a question matches a fixed pattern, one read tool runs, and a template writes the answer. It is safe by construction, but it only understands the wording its patterns expect. "How are we tracking on billing?" or "are we OK for Friday morning?" get "I can't answer that yet" even when a tool holds the answer.

AI-10 left the provider open: a self-hosted open-weight model, or a contracted hosted API. Any choice must meet NFR-03 (South African residency, no training on Gijima data) and must not weaken AI-02 to AI-09 (identity-bound, tool-only, least data, refusal, read-only, untrusted text fenced, audit, output check). The coding standards allow only open-source dependencies with an allow-listed licence without a record.

## Decision
1. **The model runs on the same machine as the API, served by Ollama** (MIT licence), with an open-weight model whose licence allows commercial use (for example Llama 3.1 8B Instruct under the Llama 3.1 Community Licence, or Qwen2.5 7B Instruct under Apache-2.0; the choice is configuration). No question, tool output or answer leaves the machine. A hosted API is not chosen: it would need a residency and no-training contract that does not exist.
2. **Off unless configured.** Both `WFM_COPILOT_MODEL_URL` and `WFM_COPILOT_MODEL` must be set; otherwise `configured_answerer()` returns the rule-based answerer. A URL that is not on this machine (localhost, 127.0.0.1, ::1) is refused unless an operator also sets `WFM_COPILOT_MODEL_ALLOW_REMOTE=1`, so a typo cannot send questions elsewhere.
3. **The rules still decide everything that is a safety matter.** The rule-based answerer runs first. Injection, pay, other people's details, write requests, refusals and every question its patterns already answer are final. Only a question the rules call "unknown" goes to the model.
4. **The model does two small, checkable jobs, and never sees what it should not:**
   - *Route*: it gets the question and the names and descriptions of the tools **this role** may call (never data) and returns one tool name or none, as JSON. Anything not in the role's list is ignored.
   - *Phrase*: it gets that one tool's output, fenced as untrusted data (`fence.py`), and writes one or two sentences.
   The tool's parameters are built from the question by the same rule code as before, not by the model. The same name check as the rules applies (a lead or agent may name only people the tool returned).
5. **Every reply still passes `guard.check()`**: every word and number must come from this request's tool output or the templates. If the phrased reply fails, or the model is slow, unreachable or off-script, the answer is the deterministic template for that tool, which always passes.
6. **Telemetry and audit are unchanged.** The question goes only into the audit reason, never into a span, log line or exception. `ModelUnavailableError` never carries the question or the reply. The audit `tools` field records the tool, and the intent is recorded as `model:<tool>` so a reviewer can see which answers the model routed.

## Licence and data position
- Ollama: MIT. It is run as a separate local service; the API talks to it over HTTP with the Python standard library, so there is no new Python dependency.
- The model weights are data, not code we link. The chosen model's licence must allow commercial use; Llama 3.1 (community licence, with an acceptable-use policy) and Qwen2.5 (Apache-2.0) both do. The model in use is named in configuration and in the deployment record.
- No data leaves the server (NFR-03, OBS-09). Ollama does not train on prompts; weights are fixed files.

## Consequences
- A server that enables it needs a GPU or a strong CPU: an 8B model answers in about one to three seconds on a mid-range GPU (12 GB) and noticeably slower on CPU. The timeout (`WFM_COPILOT_MODEL_TIMEOUT_S`, default 60) falls back to the rules' answer.
- The answers can be worded more naturally, but they can only be **as right as the tools**: the model cannot reach data the tools do not return, and the guard blocks any figure it invents. Adding understanding is therefore still mostly a matter of adding tools.
- The adversarial matrix (AI-11) runs against both answerers: the rule-based one in CI, and the model-backed one with a fake client that tries to route to a forbidden tool, invent a figure and echo planted instructions. A test against a real model is a manual step before enabling it anywhere: with `just dev-model` running, set `WFM_COPILOT_LIVE_MODEL` (for example `qwen2.5:7b-instruct`) and run `uv run pytest wfm/copilot` in `api/`; every Copilot test, the adversarial matrix and its paraphrased questions included, then goes through the real model.
- Rolling back is removing two environment variables.
- **Development (4 Dec 2026):** `just dev-model` starts Ollama 0.40.19 under Aspire with the GPU, pulls `qwen2.5:7b-instruct` (Apache-2.0, Q4_K_M, about 4.7 GB of video memory) into the `wfm-ollama` volume, warms it and keeps it loaded (`OLLAMA_KEEP_ALIVE=-1`: a cold load took 55 s, close to the 60 s timeout; warm replies take well under a second, a routed answer about 3 to 4 s). The API gets `WFM_COPILOT_MODEL_URL=http://127.0.0.1:11434`. Plain `just dev` is unchanged.
- **Real-model check (5 Dec 2026):** the whole Copilot suite (404 tests: the adversarial matrix, paraphrased and hostile questions, the tool-by-role and safety tests) passed against `qwen2.5:7b-instruct` on the development GPU. Questions the rules do not recognise were routed by the model only to tools the asking role may call (an agent to their own schedule and leave balance, a lead to their own team, a planner to the coverage summary); questions about pay or other people were refused by the rules before reaching the model. A test fails if a live run stops reaching the model. This is evidence for the owner's sign-off, not the sign-off itself: the status stays Proposed.

