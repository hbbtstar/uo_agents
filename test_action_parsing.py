#!/usr/bin/env python3
"""
Test action parsing: the regex ladder and the optional TypeSafe path.

The regex tests are characterization tests -- they lock in what parse()
does today, including the parts that are wrong, so the structured/heuristic
split and the TypeSafe path can be verified not to change it.

The TypeSafe tests use a stub client. No API key, no network.

Usage:
    python test_action_parsing.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from actions import ActionExecutor, TypeSafeParser

LOCATIONS = {
    "tavern": {"name": "The Salty Dog Tavern", "x": 1420, "y": 1710, "z": 0},
    "market": {"name": "Britain Market", "x": 1400, "y": 1700, "z": 0},
    "britain_forge": {"name": "Britain Forge", "x": 1416, "y": 1696, "z": 0},
    "despise_entrance": {"name": "Despise Entrance", "x": 1296, "y": 1082, "z": 0},
}


# --- Stubs -------------------------------------------------------------


class StubAnswer:
    def __init__(self, choice, confidence=0.9):
        self.choice = choice
        self.confidence = confidence


class StubResponse:
    def __init__(self, action, confidence=0.9, destination="unknown"):
        self.choices = {
            "action": StubAnswer(action, confidence),
            "destination": StubAnswer(destination, confidence),
        }


class StubClient:
    """Records calls and returns a canned answer."""

    def __init__(self, action="SAY", confidence=0.9, destination="unknown", raises=None):
        self.action = action
        self.confidence = confidence
        self.destination = destination
        self.raises = raises
        self.calls = []

    async def system_one(self, state, questions, **kwargs):
        self.calls.append((state, questions))
        if self.raises:
            raise self.raises
        return StubResponse(self.action, self.confidence, self.destination)

    async def aclose(self):
        pass


def make_parser(**stub_kwargs):
    """A TypeSafeParser wired to a stub instead of the real client."""
    parser = TypeSafeParser(LOCATIONS, api_key="test-key")
    client = StubClient(**stub_kwargs)
    parser._get_client = lambda: client
    return parser, client


# --- Characterization: structured formats ------------------------------


def test_structured_formats_unchanged():
    """The formats the prompt asks for parse without judgment."""
    ex = ActionExecutor(LOCATIONS)

    cases = [
        ("SAY | Aye, fine steel here.", ("SAY", "Aye, fine steel here.")),
        ("ACTION: SAY | Well met!", ("SAY", "Well met!")),
        ("MOVE | tavern", ("MOVE", "tavern")),
        ("ACTION: WAIT | keeps working", ("WAIT", "keeps working")),
        ('"Safe travels, friend."', ("SAY", "Safe travels, friend.")),
        ("WAIT.", ("WAIT", "observing")),
        ("WAIT", ("WAIT", "observing")),
    ]
    for raw, expected in cases:
        got = ex.parse(raw)
        assert got == expected, f"{raw!r}: expected {expected}, got {got}"

    # These hit _parse_structured, so parse_async must never call TypeSafe
    # for them even when one is configured.
    parser, client = make_parser(action="EMOTE")
    ex_ts = ActionExecutor(LOCATIONS, typesafe_parser=parser)
    for raw, expected in cases:
        got = asyncio.run(ex_ts.parse_async(raw))
        assert got == expected, f"{raw!r}: expected {expected}, got {got}"
    assert client.calls == [], "structured output should not reach TypeSafe"

    print("  PASS: structured_formats_unchanged")


def test_known_regex_weaknesses():
    """
    Lock in the cases the regex ladder gets wrong today.

    These are the reason the TypeSafe path exists. If any of these start
    passing, the heuristics changed and these assertions should be revisited.
    """
    ex = ActionExecutor(LOCATIONS)

    # "MOVE" with no destination silently becomes WAIT.
    assert ex.parse("MOVE.") == ("WAIT", "staying put")

    # The destination regex grabs the article, not the place -- and
    # _resolve_location's substring fallback then matches "the" against
    # "the salty dog tavern". Every destination phrased with an article
    # silently routes to the tavern, wherever the agent meant to go.
    tavern = {"type": "move", "x": 1420, "y": 1710, "z": 0}
    for raw in ("I shall head to the market",
                "I shall head to the forge",
                "I shall head to the tavern for a drink"):
        action, details = ex.parse(raw)
        assert (action, details) == ("MOVE", "the"), f"{raw!r}: {(action, details)}"
        assert ex.to_command(action, details) == tavern, f"{raw!r} -> tavern"

    # A bare article resolves too, for the same reason.
    assert ex.to_command("MOVE", "a") == tavern

    # Destinations that happen to avoid an article do work.
    action, details = ex.parse("walk to despise")
    assert ex.to_command(action, details) == {
        "type": "move", "x": 1296, "y": 1082, "z": 0}

    # Dialogue with none of the hardcoded marker words falls through to
    # Pattern 7 and only survives because it starts with a capital.
    assert ex.parse("The forge runs hot today.") == (
        "SAY", "The forge runs hot today.")

    # Same sentence lowercased is lost entirely.
    assert ex.parse("the forge runs hot today.") == ("WAIT", "observing")

    # A marker word inside an unrelated sentence forces SAY.
    assert ex.parse("wander toward the smith")[0] == "SAY"

    print("  PASS: known_regex_weaknesses")


# --- TypeSafe path -----------------------------------------------------


def test_typesafe_resolves_ambiguous_dialogue():
    parser, client = make_parser(action="SAY", confidence=0.88)
    ex = ActionExecutor(LOCATIONS, typesafe_parser=parser)

    # Lowercase, no marker words -- regex alone gives up and returns WAIT.
    raw = "the forge runs hot today."
    assert ex.parse(raw) == ("WAIT", "observing")

    assert asyncio.run(ex.parse_async(raw)) == ("SAY", raw)
    assert len(client.calls) == 1

    state, questions = client.calls[0]
    assert state["model_output"] == raw
    assert set(questions) == {"action", "destination"}, "both asked in one request"

    print("  PASS: typesafe_resolves_ambiguous_dialogue")


def test_typesafe_resolves_destination_to_canonical_key():
    """The closed set means to_command() gets a direct hit."""
    parser_market, _ = make_parser(action="MOVE", destination="market")
    ex_market = ActionExecutor(LOCATIONS, typesafe_parser=parser_market)

    raw = "I shall head to the market for supplies"

    # Regex sends this to the tavern (see test_known_regex_weaknesses).
    assert ex_market.to_command(*ex_market.parse(raw)) == {
        "type": "move", "x": 1420, "y": 1710, "z": 0}

    # TypeSafe returns a canonical key, so _resolve_location direct-hits.
    action, details = asyncio.run(ex_market.parse_async(raw))
    assert (action, details) == ("MOVE", "market")
    assert ex_market.to_command(action, details) == {
        "type": "move", "x": 1400, "y": 1700, "z": 0}

    print("  PASS: typesafe_resolves_destination_to_canonical_key")


def test_typesafe_unknown_destination_stays_put():
    parser, _ = make_parser(action="MOVE", destination="unknown")
    ex = ActionExecutor(LOCATIONS, typesafe_parser=parser)

    got = asyncio.run(ex.parse_async("I'll wander off somewhere far away"))
    assert got == ("WAIT", "staying put"), got

    print("  PASS: typesafe_unknown_destination_stays_put")


def test_destination_criteria_is_closed_set():
    parser = TypeSafeParser(LOCATIONS, api_key="test-key")
    criteria = parser._destination_criteria

    for key in LOCATIONS:
        assert key in criteria, f"{key} missing from criteria"
    assert "unknown" in criteria, "needs a no-match outcome"
    assert "The Salty Dog Tavern." == criteria["tavern"]

    # An optional description is appended when config supplies one.
    described = TypeSafeParser(
        {"tavern": {"name": "The Salty Dog Tavern", "x": 0, "y": 0, "z": 0,
                    "description": "A tavern, for drinking somewhere warm."}},
        api_key="test-key",
    )
    assert described._destination_criteria["tavern"] == (
        "The Salty Dog Tavern. A tavern, for drinking somewhere warm.")

    # A location with no name at all still gets a readable label.
    bare = TypeSafeParser({"mining_cave": {"x": 0, "y": 0, "z": 0}}, api_key="k")
    assert bare._destination_criteria["mining_cave"] == "mining cave."

    print("  PASS: destination_criteria_is_closed_set")


# --- Fallback behavior -------------------------------------------------


def test_api_error_falls_back_to_regex():
    from typesafe_sdk import TypeSafeAPITimeoutError

    parser, _ = make_parser(raises=TypeSafeAPITimeoutError(5.0))
    ex = ActionExecutor(LOCATIONS, typesafe_parser=parser)

    raw = "Aye, fine steel here"
    # Falls back to the heuristic, which catches this one via "aye".
    assert asyncio.run(ex.parse_async(raw)) == ex.parse(raw) == ("SAY", raw)

    print("  PASS: api_error_falls_back_to_regex")


def test_low_confidence_defers_to_regex():
    parser, _ = make_parser(action="EMOTE", confidence=0.2)
    parser.min_confidence = 0.6
    ex = ActionExecutor(LOCATIONS, typesafe_parser=parser)

    raw = "Aye, fine steel here"
    assert asyncio.run(ex.parse_async(raw)) == ("SAY", raw), "should use regex answer"

    # With the default floor of 0.0 the same answer is accepted.
    parser.min_confidence = 0.0
    assert asyncio.run(ex.parse_async(raw)) == ("EMOTE", raw)

    print("  PASS: low_confidence_defers_to_regex")


def test_missing_api_key_disables_cleanly():
    """No key -> no crash, no network, regex answers everything."""
    import os

    saved = os.environ.pop("TYPESAFE_API_KEY", None)
    try:
        parser = TypeSafeParser(LOCATIONS)
        ex = ActionExecutor(LOCATIONS, typesafe_parser=parser)

        raw = "the forge runs hot today."
        assert asyncio.run(ex.parse_async(raw)) == ("WAIT", "observing")
        assert parser._disabled_reason is not None
    finally:
        if saved is not None:
            os.environ["TYPESAFE_API_KEY"] = saved

    print("  PASS: missing_api_key_disables_cleanly")


def test_disabled_executor_matches_legacy_parse():
    """With no parser configured, parse_async == parse for every case."""
    ex = ActionExecutor(LOCATIONS)

    samples = [
        "SAY | Aye, fine steel here.",
        "MOVE | market",
        "WAIT.",
        "MOVE.",
        '"Well met!"',
        "I shall head to the tavern for a drink",
        "The forge runs hot today.",
        "the forge runs hot today.",
        "*nods slowly*",
        "Hmm...",
        "",
    ]
    for raw in samples:
        assert asyncio.run(ex.parse_async(raw)) == ex.parse(raw), raw

    print("  PASS: disabled_executor_matches_legacy_parse")


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: Action Parsing (regex + optional TypeSafe)")
    print("=" * 60)

    test_structured_formats_unchanged()
    test_known_regex_weaknesses()
    test_typesafe_resolves_ambiguous_dialogue()
    test_typesafe_resolves_destination_to_canonical_key()
    test_typesafe_unknown_destination_stays_put()
    test_destination_criteria_is_closed_set()
    test_api_error_falls_back_to_regex()
    test_low_confidence_defers_to_regex()
    test_missing_api_key_disables_cleanly()
    test_disabled_executor_matches_legacy_parse()

    print("\nAll action parsing tests passed!")
