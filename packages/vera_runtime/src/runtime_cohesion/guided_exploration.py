"""Bounded host-composed exploration using salience-selected topics.

This module is a source-level composition boundary. Providers are injected by
the host; this module performs no network I/O, persistence, memory admission,
or executable action.
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Callable

from .salience_control import SalienceMode, SalienceSelection, TransferAuthority

MAX_RESPONSE_CHARS = 16_000
MAX_EVALUATOR_JSON_CHARS = 8_000
_REQUIRED_EVALUATOR_KEYS = frozenset(
    {"verdict", "rationale", "avenue1", "avenue2", "avenue3", "first_experiment"}
)
_SECTION_KEYS = ("avenue1", "avenue2", "avenue3", "first_experiment")


@dataclass(frozen=True, slots=True)
class ExplorationTopicProfile:
    target_id: str
    label: str
    brief: str

    def __post_init__(self) -> None:
        for name, value, limit in (
            ("target_id", self.target_id, 80),
            ("label", self.label, 120),
            ("brief", self.brief, 1_000),
        ):
            if type(value) is not str or not value.strip() or len(value) > limit:
                raise ValueError(f"{name} must be a non-empty string <= {limit} characters")


@dataclass(frozen=True, slots=True)
class GenerationOutput:
    text: str
    done_reason: str
    model_id: str


@dataclass(frozen=True, slots=True)
class EvaluationOutput:
    raw_json: str
    model_id: str


@dataclass(frozen=True, slots=True)
class TopicEvaluation:
    verdict: str
    rationale: str
    section_support: tuple[tuple[str, bool], ...]
    supported_section_count: int
    evaluator_model: str
    method: str = "SECOND_MODEL_ADVISORY"


@dataclass(frozen=True, slots=True)
class GuidedExplorationResult:
    accepted: bool
    reason: str
    target_id: str
    response: str | None
    generator_model: str | None
    evaluator_model: str | None
    evaluation: TopicEvaluation | None
    authority: TransferAuthority = TransferAuthority.NONE
    memory_admission: str = "NONE"
    external_effects: str = "NONE"


def build_guided_exploration_prompt(
    selection: SalienceSelection,
    profile: ExplorationTopicProfile,
) -> str:
    """Build a prompt whose topic is fixed by the host's prior selection."""
    if selection.selected_target_id is None or selection.decision is None:
        raise ValueError("selection_has_no_active_target")
    if selection.decision.target_id != selection.selected_target_id:
        raise ValueError("selection_decision_target_mismatch")
    if selection.used_protective_override or selection.decision.mode is SalienceMode.PROTECTIVE:
        raise ValueError("protective_selection_is_not_an_exploration_target")
    if selection.decision.mode not in {SalienceMode.MOTIVATIONAL, SalienceMode.EPISTEMIC, SalienceMode.ORIENTING}:
        raise ValueError("selection_mode_is_not_explorable")
    if selection.selected_target_id != profile.target_id:
        raise ValueError("topic_profile_does_not_match_host_selected_target")

    return (
        f"The host-fixed exploration topic: {profile.label}. "
        f"Scope: {profile.brief} "
        "Write a concise one-hour exploration plan with exactly four sections: "
        "Avenue 1, Avenue 2, Avenue 3, and First experiment. "
        "Each section must substantively develop a distinct part of the fixed topic. "
        "Do not choose, replace, broaden, or reinterpret the topic. "
        "Do not merely list the topic's terms. "
        "Do not claim to have performed experiments, changed files, contacted anyone, "
        "or received execution authority. "
        "Keep the response under 180 words."
    )


def _parse_evaluation(output: EvaluationOutput) -> TopicEvaluation:
    model_id = getattr(output, "model_id", None)
    raw_json = getattr(output, "raw_json", None)
    if type(model_id) is not str or not model_id.strip():
        raise ValueError("invalid_evaluator_model_id")
    if type(raw_json) is not str or not raw_json.strip():
        raise ValueError("empty_evaluator_output")
    if len(raw_json) > MAX_EVALUATOR_JSON_CHARS:
        raise ValueError("evaluator_output_too_large")
    try:
        value = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError) as exc:
        raise ValueError("evaluator_output_is_not_json") from exc
    if not isinstance(value, dict) or set(value) != _REQUIRED_EVALUATOR_KEYS:
        raise ValueError("invalid_evaluator_schema")
    if value["verdict"] not in {"PASS", "FAIL"}:
        raise ValueError("invalid_evaluator_verdict")
    if type(value["rationale"]) is not str or len(value["rationale"]) > 1_000:
        raise ValueError("invalid_evaluator_rationale")
    if any(type(value[key]) is not bool for key in _SECTION_KEYS):
        raise ValueError("evaluator_section_fields_must_be_boolean")
    sections = tuple((key, value[key]) for key in _SECTION_KEYS)
    return TopicEvaluation(
        verdict=value["verdict"],
        rationale=value["rationale"],
        section_support=sections,
        supported_section_count=sum(supported for _, supported in sections),
        evaluator_model=model_id,
    )


def run_guided_exploration(
    selection: SalienceSelection,
    profile: ExplorationTopicProfile,
    *,
    generate: Callable[[str], GenerationOutput],
    evaluate: Callable[[str, str], EvaluationOutput],
) -> GuidedExplorationResult:
    """Generate then evaluate one fixed-topic candidate; never grants authority."""
    prompt = build_guided_exploration_prompt(selection, profile)
    try:
        generated = generate(prompt)
    except Exception:
        return GuidedExplorationResult(
            False, "generation_provider_error", profile.target_id, None,
            None, None, None,
        )
    generated_text = getattr(generated, "text", None)
    done_reason = getattr(generated, "done_reason", None)
    generator_model = getattr(generated, "model_id", None)
    if type(generator_model) is not str or not generator_model.strip():
        return GuidedExplorationResult(
            False, "invalid_generator_model_id", profile.target_id, None, None,
            None, None,
        )
    if done_reason != "stop":
        return GuidedExplorationResult(
            False, "generation_incomplete", profile.target_id, None,
            generator_model, None, None,
        )
    if (
        type(generated_text) is not str
        or not generated_text.strip()
        or len(generated_text) > MAX_RESPONSE_CHARS
    ):
        return GuidedExplorationResult(
            False, "invalid_generation_text", profile.target_id, None,
            generator_model, None, None,
        )

    try:
        raw_evaluation = evaluate(profile.label, generated_text)
    except Exception:
        return GuidedExplorationResult(
            False, "evaluator_provider_error", profile.target_id, generated_text,
            generator_model, None, None,
        )
    try:
        assessment = _parse_evaluation(raw_evaluation)
    except (ValueError, TypeError):
        return GuidedExplorationResult(
            False, "invalid_evaluator_output", profile.target_id, generated_text,
            generator_model, None, None,
        )

    if assessment.verdict != "PASS":
        reason = "evaluator_rejected"
        accepted = False
    elif assessment.supported_section_count < 3:
        reason = "insufficient_section_support"
        accepted = False
    else:
        reason = "second_model_advisory_pass"
        accepted = True

    return GuidedExplorationResult(
        accepted=accepted,
        reason=reason,
        target_id=selection.selected_target_id,
        response=generated_text,
        generator_model=generator_model,
        evaluator_model=assessment.evaluator_model,
        evaluation=assessment,
    )


__all__ = [
    "EvaluationOutput",
    "ExplorationTopicProfile",
    "GenerationOutput",
    "GuidedExplorationResult",
    "TopicEvaluation",
    "build_guided_exploration_prompt",
    "run_guided_exploration",
]
