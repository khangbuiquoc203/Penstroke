"""How options for search are scored, and which one the rule picks."""

import pytest

from proofs.questions import Question, Source
from proofs.search import Score, choose, place_of_right_page


def _question(*pages: str, disagree: bool = False) -> Question:
    sources = tuple(Source(page, "words") for page in pages)
    return Question("clef", "one", "How long?", "Two days", "A person", sources, disagree)


@pytest.mark.parametrize(
    ("question", "found", "place"),
    [
        (_question("a"), ["x", "a", "a"], 2),
        (_question("a"), ["x", "y"], None),
        (_question("a", "b"), ["x", "b", "a"], 2),
        (_question("a", "b", disagree=True), ["x", "b", "y", "a"], 4),
        (_question("a", "b", disagree=True), ["a", "x"], None),
    ],
    ids=["second", "missing", "either is enough", "both are needed", "one of two is missing"],
)
def test_the_place_of_the_right_page(
    question: Question, found: list[str], place: int | None
) -> None:
    assert place_of_right_page(question, found) == place


def _score(name: str, right: str, slowest_ms: float = 10) -> Score:
    """`right` has a 1 for each question whose page is in the first five."""
    places = {f"q{n}": 1 if mark == "1" else 6 for n, mark in enumerate(right)}
    return Score(name=name, places=places, slow_ms=slowest_ms)


@pytest.mark.parametrize(
    ("scores", "winner"),
    [
        ([_score("simple", "110000"), _score("complex", "111100")], "simple"),
        ([_score("simple", "110000"), _score("complex", "111110")], "complex"),
        ([_score("simple", "110000"), _score("complex", "001111")], "simple"),
        # Each step is against the winner so far, not against the first option.
        (
            [_score("a", "000000"), _score("b", "111000"), _score("c", "111110")],
            "b",
        ),
        ([_score("simple", "110000"), _score("complex", "111111", 201)], "simple"),
    ],
    ids=["gains two", "gains three", "gains four and loses two", "step by step", "too slow"],
)
def test_the_simpler_option_wins_unless_three_more_are_right(
    scores: list[Score], winner: str
) -> None:
    assert choose(scores).name == winner


def test_a_place_after_the_fifth_is_not_right() -> None:
    score = Score(name="a", places={"q1": 5, "q2": 6, "q3": None}, slow_ms=1)

    assert score.right == {"q1"}


def test_options_must_answer_the_same_questions() -> None:
    with pytest.raises(ValueError, match="same questions"):
        choose([_score("a", "11"), _score("b", "111")])
