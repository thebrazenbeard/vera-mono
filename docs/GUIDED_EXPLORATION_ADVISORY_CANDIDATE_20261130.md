# Guided exploration advisory candidate — 2026-11-30

## Purpose

Extend Vera Mono's existing typed salience selection with a bounded, host-composed
exploration path. The host fixes the topic before generation; a separate local model
reviews the generated candidate for topical adherence. The critic cannot change the
selected topic or grant action, memory, or execution authority.

This is a source-level capability under `runtime_cohesion`. It is not a new standalone
runtime, sibling-repository dependency, installed plugin, selected Desktop route, or
qualified Vera cognition behavior.

## Architecture

1. `select_salient_target` produces the typed host-side selection.
2. `ExplorationTopicProfile` binds one exact target ID, human-readable label, and
   bounded topic brief. A mismatch or protective override is rejected.
3. An injected generator receives a prompt that fixes the host-selected topic.
4. Generation must complete with `done_reason=stop`, non-empty text, and the
   configured response bound.
5. An injected evaluator receives the fixed topic label and generated response.
6. Its JSON must match the exact schema in
   `architecture/VERA_GUIDED_EXPLORATION_V1.json`, with boolean section fields.
7. A candidate passes the local advisory only when the evaluator says PASS and at
   least three of four sections are supported.

No model transport is embedded in this package. A host may supply Ollama callbacks,
but endpoint selection, process lifecycle, model identity, and transport trust remain
owned by that host.

## Local evidence on Lappy

The candidate was exercised through the newly added package function with the
currently available Ollama model tags:

- Generator: `qwen3.5:0.8b`; completed in 11.126 seconds and emitted 122 tokens.
- Evaluator: `qwen3:4b-instruct`; completed in 17.084 seconds and emitted 83 tokens.
- Selected topic: `computational_origami`, selection mode `MOTIVATIONAL`.
- Evaluator result: PASS, all four sections supported.
- Candidate result: accepted as `second_model_advisory_pass`.

The same code path was then used against three adversarial Star Trek fixtures. The
4B evaluator rejected all three: off-topic starship physics, distributed negation,
and quoted/keyword-stuffed mentions. Each rejection returned false for all four
sections.

These are small, locally authored probe cases run by the same operator on the same
host. The generator and evaluator are separate model tags, but this is not
independent review, external evaluator custody, statistical calibration, or a
representative held-out qualification set. Model tags are local names, not
cryptographic loaded-weight attestation.

## Verification

The focused Lappy command:

```powershell
python -m pytest -q tests/test_guided_exploration.py tests/test_salience_control.py tests/test_local_affective_binding.py
```

returned **21 passed**, one pytest-asyncio deprecation warning. The two additional
provider-outage tests were first run red (both escaped provider exceptions), then
passed after the composition boundary returned explicit fail-closed outcomes.

The full Vera Mono suite on the final source revision returned **1,078 passed,
104 skipped, 2 warnings**, exit code 0. The run used a fresh worktree-local
`--basetemp` because the host's default pytest temp directory denied `os.scandir`;
changing the temp route removed the setup errors without changing permissions.

Packaging also passed: `vera_mono-0.1.0-py3-none-any.whl`, 868,027 bytes,
SHA-256 `984d5667d6614c8f23733335b86e04873794d258f29b928bb62171406b9f7791`.
The wheel contains `runtime_cohesion/guided_exploration.py` byte-for-byte equal to
the tested source. Installing that wheel into an isolated target and exercising
its normal candidate path plus generator-outage fail-closed path both passed.

These results qualify the source candidate and package artifact only. They do not
establish an installed Vera Desktop route, live runtime consumption, calibrated
critic reliability, independent behavioral review, or deployment.
