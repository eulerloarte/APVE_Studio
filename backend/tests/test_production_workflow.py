import pytest
from hypothesis import given
from hypothesis import strategies as st

from apve.modules.production.domain.workflow import Conflict, State, validate_transition


@given(st.sampled_from(tuple(State)))
def test_cancelled_production_never_transitions(target: State) -> None:
    with pytest.raises(Conflict):
        validate_transition(State.CANCELLED, target)


@given(st.sampled_from(tuple(state for state in State if state is not State.FINAL_VALIDATING)))
def test_completion_requires_final_validation(source: State) -> None:
    with pytest.raises(Conflict):
        validate_transition(source, State.COMPLETED)


def test_terminal_completion_follows_the_expected_order() -> None:
    states = (
        State.CREATED,
        State.PLAN_VALIDATED,
        State.AUDIO_READY,
        State.COMPILING,
        State.COMPILED,
        State.PREVIEW_RENDERING,
        State.PREVIEW_READY,
        State.QUALITY_CHECKING,
        State.QUALITY_APPROVED,
        State.RENDERING,
        State.FINAL_VALIDATING,
        State.COMPLETED,
    )
    for source, target in zip(states, states[1:], strict=False):
        validate_transition(source, target)
