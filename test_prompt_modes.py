#!/usr/bin/env python3
"""
Test prompt modes: "ollama" must reproduce the old prompts byte for byte
(the prefix-cache layout depends on it); "chatml_prefill" must render the
cue into the assistant turn and drive the two-step decision.

All mocked. No Ollama needed.

Usage:
    python test_prompt_modes.py
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from actions import ActionExecutor
from agents import Agent
from llm.client import OllamaClient
from mind.llm_planner import LLMPlanner

LOCATIONS = {
    "tavern": {"name": "The Salty Dog Tavern", "x": 1420, "y": 1710, "z": 0},
    "market": {"name": "Britain Market", "x": 1400, "y": 1700, "z": 0},
    "britain_forge": {"name": "Britain Forge", "x": 1416, "y": 1696, "z": 0},
}


def make_agent():
    a = Agent(name="Cedric", personality="A gruff blacksmith.", speech_style="Plain words.",
              goals=["Craft quality weapons"], home_location="britain_forge")
    a.known_locations = list(LOCATIONS)
    a.current_location = "britain_forge"
    return a


class ScriptedLLM:
    """Answers by prefill (cue); records every call."""

    def __init__(self, mode, answers):
        self.prompt_mode = mode
        self.answers = answers
        self.calls = []

    async def generate(self, prompt, prefill=None, **kw):
        self.calls.append({"prompt": prompt, "prefill": prefill, **kw})
        return self.answers.get(prefill, "")


class LegacyLLM:
    """A client with no prompt_mode attribute at all (older mocks)."""

    def __init__(self):
        self.calls = []

    async def generate(self, prompt, **kw):
        self.calls.append({"prompt": prompt, **kw})
        return "WAIT | keeps working"


# --- rendering ---------------------------------------------------------


def test_ollama_mode_renders_byte_identical():
    c = OllamaClient(prompt_mode="ollama")
    text, raw = c.render("BODY", "ACTION:")
    assert (text, raw) == ("BODY\n\nACTION:", False)
    assert c.render("BODY", None) == ("BODY", False)
    print("  PASS: ollama_mode_renders_byte_identical")


def test_chatml_mode_renders_assistant_prefill():
    c = OllamaClient(prompt_mode="chatml_prefill")
    text, raw = c.render("BODY", "ACTION:")
    assert raw is True
    assert text == (
        "<|im_start|>user\nBODY<|im_end|>\n"
        "<|im_start|>assistant\n<think>\n\n</think>\n\nACTION:"
    ), text
    print("  PASS: chatml_mode_renders_assistant_prefill")


def test_unknown_mode_rejected():
    try:
        OllamaClient(prompt_mode="nope")
    except ValueError:
        print("  PASS: unknown_mode_rejected")
        return
    raise AssertionError("expected ValueError")


# --- default path unchanged --------------------------------------------


def test_ollama_mode_think_sends_full_prompt_once():
    a = make_agent()
    llm = LegacyLLM()
    out = asyncio.run(a.think("No one else is around.", llm, {"recent_chat": []}))
    assert out == "WAIT | keeps working"
    assert len(llm.calls) == 1
    p = llm.calls[0]["prompt"]
    assert p.endswith("\n\nACTION:"), "cue stays at the end of the prompt"
    assert "EXAMPLES:" in p, "ollama mode keeps the format examples"
    assert "prefill" not in llm.calls[0], "no prefill kwarg on the legacy path"
    assert llm.calls[0]["max_tokens"] == 32 and llm.calls[0]["stop"] == ["\n"]

    llm = LegacyLLM()
    asyncio.run(a.think("x", llm, {"recent_chat": [{"speaker": "Finn", "text": "Hi"}]}))
    assert llm.calls[0]["prompt"].endswith("\n\nYour reply:")
    print("  PASS: ollama_mode_think_sends_full_prompt_once")


def test_strip_cue_is_exact_inverse_of_render():
    a = make_agent()
    prompt = a._build_decision_prompt("SIT", "MEM")
    body = a._strip_cue(prompt, a.DECISION_CUE)
    text, _ = OllamaClient(prompt_mode="ollama").render(body, a.DECISION_CUE)
    assert text == prompt, "ollama-mode render must reproduce the original prompt exactly"
    print("  PASS: strip_cue_is_exact_inverse_of_render")


# --- two-step decisions ------------------------------------------------


def test_two_step_wait_is_one_call():
    a = make_agent()
    llm = ScriptedLLM("chatml_prefill", {"ACTION:": " WAIT"})
    out = asyncio.run(a.think("No one else is around.", llm, {"recent_chat": []}))
    assert out == "WAIT | keeps working", out
    assert len(llm.calls) == 1
    assert llm.calls[0]["prefill"] == "ACTION:" and llm.calls[0]["max_tokens"] == 4
    assert not llm.calls[0]["prompt"].endswith("ACTION:"), "cue moved out of the body"
    print("  PASS: two_step_wait_is_one_call")


def test_two_step_say_generates_line():
    a = make_agent()
    llm = ScriptedLLM("chatml_prefill", {
        "ACTION:": " SAY\n\nReasoning: someone is here",   # what qwen3 actually emits
        'Cedric says: "': ' *nods* Well met, Aldric. Need steel?',
    })
    out = asyncio.run(a.think("You see: Aldric (nearby).", llm, {"recent_chat": []}))
    assert out == "SAY | Well met, Aldric. Need steel?", out
    assert [c["prefill"] for c in llm.calls] == ["ACTION:", 'Cedric says: "']
    assert '"' in llm.calls[1]["stop"]
    assert "EXAMPLES:" not in llm.calls[0]["prompt"], "no format examples in prefill mode"
    assert "no stage directions" in llm.calls[1]["prompt"]
    assert "You see: Aldric" in llm.calls[1]["prompt"]
    # Both calls extend the same static prefix (the cached part) ...
    static = a._static_prefix(include_examples=False)
    assert llm.calls[0]["prompt"].startswith(static) and llm.calls[1]["prompt"].startswith(static)
    # ... but the line prompt carries no memories: they held the NPC's own
    # last line and the model copied it verbatim.
    assert "RECENT MEMORIES" in llm.calls[0]["prompt"]
    assert "RECENT MEMORIES" not in llm.calls[1]["prompt"]
    print("  PASS: two_step_say_generates_line")


def test_two_step_move_picks_known_destination():
    a = make_agent()
    for answer, expect in [(" tavern", "tavern"), ("The Salty Dog Tavern.", "tavern"),
                           ("Britain market", "market"),
                           ('"britain_forge"', None),      # already standing there
                           ("the moon", None), ("", None)]:
        llm = ScriptedLLM("chatml_prefill", {"ACTION:": " MOVE", "DESTINATION:": answer})
        out = asyncio.run(a.think("No one else is around.", llm, {"recent_chat": []}))
        if expect:
            assert out == f"MOVE | {expect}", (answer, out)
            assert ActionExecutor(LOCATIONS).to_command(*ActionExecutor(LOCATIONS).parse(out))["type"] == "move"
        else:
            assert out == "WAIT | staying put", (answer, out)
        assert llm.calls[1]["prompt"].endswith("reply with just its name:\ntavern, market")
        assert llm.calls[1]["prompt"].startswith(a._static_prefix(include_examples=False))
    print("  PASS: two_step_move_picks_known_destination")


def test_two_step_move_nowhere_else_to_go():
    a = make_agent(); a.known_locations = ["britain_forge"]
    llm = ScriptedLLM("chatml_prefill", {"ACTION:": " MOVE"})
    assert asyncio.run(a.think("x", llm, {"recent_chat": []})) == "WAIT | staying put"
    assert len(llm.calls) == 1
    print("  PASS: two_step_move_nowhere_else_to_go")


def test_clean_line_keeps_inner_emphasis():
    c = Agent._clean_line
    assert c(' *nods* "Well met, Aldric."') == "Well met, Aldric."
    assert c('"Fine steel here." *turns back to the anvil*') == "Fine steel here."
    assert c("studying the *Codex* of Mondain") == "studying the Codex of Mondain"
    assert c(" *shrugs* ") == ""
    assert c("\u201cAye.\u201d") == "Aye."
    # Live: closing quote the model never opened, then narration.
    assert c('Aldric? What\'s your business here?" (gruff but warm, eyes fixed on the anvil)') == "Aldric? What's your business here?"
    assert c('"Steel waits for no one." She turns back to the fire.') == "Steel waits for no one."
    assert c("No swords today. (shrugs)") == "No swords today."
    assert c("It's a smith's life, isn't it?") == "It's a smith's life, isn't it?", "apostrophes are not quotes"
    assert c("\u2014do you see any glimmers?") == "do you see any glimmers?"
    print("  PASS: clean_line_keeps_inner_emphasis")


def test_two_step_move_without_locations_stays_put():
    a = make_agent(); a.known_locations = []
    llm = ScriptedLLM("chatml_prefill", {"ACTION:": " MOVE"})
    assert asyncio.run(a.think("x", llm, {"recent_chat": []})) == "WAIT | staying put"
    assert len(llm.calls) == 1, "no destination call without a location list"
    print("  PASS: two_step_move_without_locations_stays_put")


def test_two_step_garbage_verb_waits():
    a = make_agent()
    for junk in ("", "   ", "Okay, the user wants me to", "\"SHOOT.\"", "Emote"):
        llm = ScriptedLLM("chatml_prefill", {"ACTION:": junk})
        out = asyncio.run(a.think("x", llm, {"recent_chat": []}))
        assert out == "WAIT | keeps working", (junk, out)
        assert len(llm.calls) == 1
    print("  PASS: two_step_garbage_verb_waits")


def test_two_step_empty_line_falls_back():
    a = make_agent()
    llm = ScriptedLLM("chatml_prefill", {"ACTION:": " SAY", 'Cedric says: "': " *shrugs* "})
    assert asyncio.run(a.think("x", llm, {"recent_chat": []})) == "WAIT | keeps working"
    print("  PASS: two_step_empty_line_falls_back")


def test_chatml_reply_prefills_name_and_wraps_say():
    a = make_agent()
    llm = ScriptedLLM("chatml_prefill", {'Cedric says: "': 'None for sale, Finn.'})
    out = asyncio.run(a.think("x", llm, {"recent_chat": [{"speaker": "Finn", "text": "Swords?"}]}))
    assert out == "SAY | None for sale, Finn.", out
    assert llm.calls[0]["prefill"] == 'Cedric says: "' and '"' in llm.calls[0]["stop"]
    assert "EXAMPLES:" not in llm.calls[0]["prompt"]
    assert not llm.calls[0]["prompt"].endswith("Your reply:")
    assert 'Finn just said to you: "Swords?"' in llm.calls[0]["prompt"]
    assert llm.calls[0]["prompt"].startswith(a._static_prefix(include_examples=False))
    assert "RECENT MEMORIES" not in llm.calls[0]["prompt"]
    # The executor sees a structured SAY, never the keyword-guessing path.
    assert ActionExecutor(LOCATIONS)._parse_structured(out) == ("SAY", "None for sale, Finn.")
    print("  PASS: chatml_reply_prefills_name_and_wraps_say")


def test_planner_prefill_by_mode():
    pl = LLMPlanner(personality="Restless.", archetype="explorer", interval=0)
    drives = {"exploration": 0.8}
    llm = ScriptedLLM("chatml_prefill", {'YOUR NEXT GOAL: "': 'Explore Despise'})
    assert asyncio.run(pl.generate_goal(llm, drives, "At bank.", [])) == "Explore Despise"
    assert llm.calls[0]["prefill"] == 'YOUR NEXT GOAL: "' and '"' in llm.calls[0]["stop"]
    assert not llm.calls[0]["prompt"].endswith("YOUR NEXT GOAL:")
    assert "Hunt skeletons" not in llm.calls[0]["prompt"], "no quoted examples to copy in prefill mode"
    # The echoed format hint that came back in the live run is rejected.
    assert pl._parse_goal("(5-10 words)") is None
    assert pl._parse_goal('"Mine ore at the cave"') == "Mine ore at the cave"

    pl = LLMPlanner(personality="Restless.", archetype="explorer", interval=0)
    legacy = LegacyLLM(); legacy.generate = _legacy_goal(legacy)
    assert asyncio.run(pl.generate_goal(legacy, drives, "At bank.", [])) == "Mine ore"
    assert legacy.calls[0]["prompt"].endswith("\n\nYOUR NEXT GOAL:")
    assert '- "Hunt skeletons in Despise dungeon"' in legacy.calls[0]["prompt"], "ollama mode keeps examples"
    print("  PASS: planner_prefill_by_mode")


def _legacy_goal(obj):
    async def generate(prompt, **kw):
        obj.calls.append({"prompt": prompt, **kw}); return "Mine ore"
    return generate


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: Prompt Modes (ollama vs chatml_prefill, two-step think)")
    print("=" * 60)

    test_ollama_mode_renders_byte_identical()
    test_chatml_mode_renders_assistant_prefill()
    test_unknown_mode_rejected()
    test_ollama_mode_think_sends_full_prompt_once()
    test_strip_cue_is_exact_inverse_of_render()
    test_two_step_wait_is_one_call()
    test_two_step_say_generates_line()
    test_two_step_move_picks_known_destination()
    test_two_step_move_without_locations_stays_put()
    test_two_step_move_nowhere_else_to_go()
    test_clean_line_keeps_inner_emphasis()
    test_two_step_garbage_verb_waits()
    test_two_step_empty_line_falls_back()
    test_chatml_reply_prefills_name_and_wraps_say()
    test_planner_prefill_by_mode()

    print("\nAll prompt mode tests passed!")
