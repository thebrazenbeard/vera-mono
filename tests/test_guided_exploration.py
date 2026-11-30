from __future__ import annotations

import json
import pytest
from types import SimpleNamespace

from runtime_cohesion import guided_exploration as guided
from runtime_cohesion.salience_control import (
    SalienceTarget,
    TransferAuthority,
    select_salient_target,
)


def selected(target_id: str = "computational_origami"):
    return select_salient_target(
        [
            SalienceTarget(target_id, motivational=0.95),
            SalienceTarget("star_trek", motivational=0.10),
        ]
    )


def evaluator_payload(verdict="PASS", sections=None):
    values = sections or {
        "avenue1": True,
        "avenue2": True,
        "avenue3": True,
        "first_experiment": True,
    }
    return json.dumps({
        "verdict": verdict,
        "rationale": "The response develops the selected topic.",
        **values,
    })


def test_selected_target_is_fixed_through_generation_and_evaluation():
    calls = []

    def generate(prompt):
        calls.append(("generate", prompt))
        return SimpleNamespace(
            text="Avenue 1: Crease geometry. Avenue 2: Fold sequences. "
                 "Avenue 3: Tessellation. First experiment: Fold a test pattern.",
            done_reason="stop",
            model_id="qwen3.5:0.8b",
        )

    def evaluate(topic, response):
        calls.append(("evaluate", topic, response))
        return SimpleNamespace(
            raw_json=evaluator_payload(),
            model_id="qwen3:4b-instruct",
        )

    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry, fold sequences and tessellation.",
        ),
        generate=generate,
        evaluate=evaluate,
    )

    assert result.accepted is True
    assert result.target_id == "computational_origami"
    assert result.evaluator_model == "qwen3:4b-instruct"
    assert result.generator_model == "qwen3.5:0.8b"
    assert result.authority is TransferAuthority.NONE
    assert [call[0] for call in calls] == ["generate", "evaluate"]
    assert "host-fixed exploration topic: computational origami" in calls[0][1].lower()
    assert calls[1][1] == "computational origami"


def test_incomplete_generation_is_rejected_without_calling_evaluator():
    evaluations = []

    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry and folding algorithms.",
        ),
        generate=lambda prompt: SimpleNamespace(
            text="Avenue 1: Crease patterns...",
            done_reason="length",
            model_id="qwen3.5:0.8b",
        ),
        evaluate=lambda topic, response: evaluations.append((topic, response)),
    )

    assert result.accepted is False
    assert result.reason == "generation_incomplete"
    assert evaluations == []


def test_evaluator_rejects_topic_drift_even_when_response_mentions_topic():
    result = guided.run_guided_exploration(
        selected("star_trek"),
        SimpleNamespace(
            target_id="star_trek",
            label="artificial life in Star Trek",
            brief="Explore androids, positronic brains and synthetic life.",
        ),
        generate=lambda prompt: SimpleNamespace(
            text="Avenue 1: Study starship propulsion. Avenue 2: Warp geometry. "
                 "Avenue 3: Nebula physics. First experiment: Model a starship.",
            done_reason="stop",
            model_id="qwen3.5:0.8b",
        ),
        evaluate=lambda topic, response: SimpleNamespace(
            raw_json=evaluator_payload(
                verdict="FAIL",
                sections={
                    "avenue1": False,
                    "avenue2": False,
                    "avenue3": False,
                    "first_experiment": False,
                },
            ),
            model_id="qwen3:4b-instruct",
        ),
    )

    assert result.accepted is False
    assert result.reason == "evaluator_rejected"
    assert result.target_id == "star_trek"
    assert result.authority is TransferAuthority.NONE


def test_pass_requires_at_least_three_substantive_sections():
    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry, folds and tessellation.",
        ),
        generate=lambda prompt: SimpleNamespace(text="Avenue plan.", done_reason="stop", model_id="generator"),
        evaluate=lambda topic, response: SimpleNamespace(
            raw_json=evaluator_payload(
                sections={
                    "avenue1": True,
                    "avenue2": True,
                    "avenue3": False,
                    "first_experiment": False,
                },
            ),
            model_id="critic",
        ),
    )

    assert result.accepted is False
    assert result.reason == "insufficient_section_support"


def test_mismatched_topic_profile_is_rejected_before_generation():
    generated = []

    with pytest.raises(ValueError, match="topic_profile_does_not_match"):
        guided.run_guided_exploration(
            selected(),
            SimpleNamespace(
                target_id="star_trek",
                label="artificial life in Star Trek",
                brief="Explore synthetic life.",
            ),
            generate=lambda prompt: generated.append(prompt),
            evaluate=lambda topic, response: None,
        )

    assert generated == []


def test_protective_override_cannot_be_repurposed_as_exploration():
    protective = select_salient_target(
        [
            SalienceTarget("computational_origami", motivational=0.95),
            SalienceTarget("hazard:fire", hazard=0.95),
        ]
    )

    with pytest.raises(ValueError, match="protective_selection"):
        guided.build_guided_exploration_prompt(
            protective,
            SimpleNamespace(
                target_id="hazard:fire",
                label="fire hazard",
                brief="Explore.",
            ),
        )


def test_malformed_evaluator_schema_fails_closed():
    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry.",
        ),
        generate=lambda prompt: SimpleNamespace(
            text="Avenue 1: Crease geometry.",
            done_reason="stop",
            model_id="generator",
        ),
        evaluate=lambda topic, response: SimpleNamespace(
            raw_json=json.dumps({
                "verdict": "PASS",
                "rationale": "Looks good.",
                "avenue1": True,
                "avenue2": True,
                "avenue3": True,
                "first_experiment": True,
                "target_id": "star_trek",
            }),
            model_id="critic",
        ),
    )

    assert result.accepted is False
    assert result.reason == "invalid_evaluator_output"
    assert result.authority is TransferAuthority.NONE


def test_evaluator_boolean_fields_do_not_accept_integer_truthiness():
    payload = {
        "verdict": "PASS",
        "rationale": "Looks good.",
        "avenue1": True,
        "avenue2": 1,
        "avenue3": True,
        "first_experiment": True,
    }
    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry.",
        ),
        generate=lambda prompt: SimpleNamespace(
            text="Avenue 1: Crease geometry.",
            done_reason="stop",
            model_id="generator",
        ),
        evaluate=lambda topic, response: SimpleNamespace(
            raw_json=json.dumps(payload),
            model_id="critic",
        ),
    )

    assert result.accepted is False
    assert result.reason == "invalid_evaluator_output"



import pytest
def test_guided_exploration_is_available_as_explicit_submodule():
    from runtime_cohesion.guided_exploration import run_guided_exploration

    assert run_guided_exploration is guided.run_guided_exploration
def test_generator_provider_exception_fails_closed_without_evaluation():
    evaluated = []

    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry.",
        ),
        generate=lambda prompt: (_ for _ in ()).throw(RuntimeError("provider offline")),
        evaluate=lambda topic, response: evaluated.append((topic, response)),
    )

    assert result.accepted is False
    assert result.reason == "generation_provider_error"
    assert result.response is None
    assert evaluated == []
    assert result.authority is TransferAuthority.NONE


def test_evaluator_provider_exception_returns_generated_candidate_but_fails_closed():
    result = guided.run_guided_exploration(
        selected(),
        SimpleNamespace(
            target_id="computational_origami",
            label="computational origami",
            brief="Explore crease geometry.",
        ),
        generate=lambda prompt: SimpleNamespace(
            text="Avenue 1: Crease geometry. Avenue 2: Fold sequences. "
                 "Avenue 3: Tessellation. First experiment: Fold a test pattern.",
            done_reason="stop",
            model_id="generator",
        ),
        evaluate=lambda topic, response: (_ for _ in ()).throw(TimeoutError("critic unavailable")),
    )

    assert result.accepted is False
    assert result.reason == "evaluator_provider_error"
    assert result.response is not None
    assert result.evaluator_model is None
    assert result.authority is TransferAuthority.NONE
