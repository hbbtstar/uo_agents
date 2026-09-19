#!/usr/bin/env python3
"""
Test NPC gating: which ticks spend an LLM call, and how many are saved.

Deterministic -- time is injected, no Ollama needed.

Usage:
    python test_npc_gate.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from mind.npc_gate import NpcGate

TICK = 2.0


def state(players=(), chat=()):
    return {
        "location": "britain_forge",
        "nearby_players": [{"name": n, "distance": d} for n, d in players],
        "recent_chat": [{"speaker": s, "text": t} for s, t in chat],
    }


def run(gate, ticks):
    """Feed a list of game states at TICK spacing; return per-tick results."""
    out = []
    for i, gs in enumerate(ticks):
        now = i * TICK
        think, reason = gate.should_think(gs, now=now)
        if think:
            gate.mark_thought(now=now)
        out.append((think, reason))
    return out


# --- Individual triggers -----------------------------------------------


def test_alone_thinks_only_on_idle_interval():
    gate = NpcGate(idle_interval=60.0)
    # 61 ticks alone = 120s. Expect thinks at t=0 (never thought) and t=60.
    results = run(gate, [state()] * 61)
    thinks = [i for i, (t, _) in enumerate(results) if t]
    assert thinks == [0, 30, 60], thinks  # t = 0s, 60s, 120s
    assert results[1][1].startswith("alone, idle"), results[1][1]
    print("  PASS: alone_thinks_only_on_idle_interval")


def test_chat_always_thinks():
    gate = NpcGate()
    gate.mark_thought(now=0.0)  # just thought
    think, reason = gate.should_think(state(chat=[("Aldric", "Hail!")]), now=1.0)
    assert think and reason == "someone spoke", (think, reason)
    print("  PASS: chat_always_thinks")


def test_player_arrival_thinks_immediately():
    gate = NpcGate(social_cooldown=20.0)
    gate.mark_thought(now=0.0)
    # Nobody, then Aldric walks up 2s later: greet despite cooldown.
    assert gate.should_think(state(), now=0.0)[0] is False
    think, reason = gate.should_think(state(players=[("Aldric", 3)]), now=2.0)
    assert think and "Aldric arrived" in reason, (think, reason)
    print("  PASS: player_arrival_thinks_immediately")


def test_lingering_player_respects_cooldown():
    gate = NpcGate(social_cooldown=20.0)
    ticks = [state(players=[("Aldric", 3)])] * 16  # 32s of Aldric standing there
    results = run(gate, ticks)
    thinks = [i for i, (t, _) in enumerate(results) if t]
    # t=0 arrival, then t=20 (tick 10) cooldown elapsed. Not every tick.
    assert thinks == [0, 10], thinks
    assert "cooldown" in results[1][1]
    print("  PASS: lingering_player_respects_cooldown")


def test_distant_player_is_not_company():
    gate = NpcGate(social_distance=5)
    gate.mark_thought(now=0.0)
    think, reason = gate.should_think(state(players=[("Finn", 12)]), now=2.0)
    assert think is False and reason.startswith("alone"), (think, reason)
    print("  PASS: distant_player_is_not_company")


def test_player_leaving_and_returning_regreets():
    gate = NpcGate(social_cooldown=20.0)
    seq = [state(players=[("Aldric", 3)]), state(), state(players=[("Aldric", 3)])]
    results = run(gate, seq)
    assert [t for t, _ in results] == [True, False, True], results
    print("  PASS: player_leaving_and_returning_regreets")


# --- The number that matters -------------------------------------------


def test_call_reduction_on_realistic_session():
    """
    5 minutes of a blacksmith's life at 2s ticks:
      - 0:00-2:00  alone at the forge
      - 2:00-2:30  Aldric walks up, stands there, speaks twice
      - 2:30-5:00  alone again
    Ungated: one LLM call per tick. Gated: count them.
    """
    ticks = []
    for i in range(150):  # 300s
        t = i * TICK
        if 120 <= t < 150:
            chat = [("Aldric", "Hail!")] if t in (120.0, 136.0) else []
            ticks.append(state(players=[("Aldric", 2)], chat=chat))
        else:
            ticks.append(state())

    gate = NpcGate(social_cooldown=20.0, idle_interval=60.0)
    results = run(gate, ticks)
    gated = sum(1 for t, _ in results if t)
    ungated = len(ticks)

    # Expected calls: idle 0/60/(120 replaced by arrival)/180/240 + arrival
    # 120 + chat 136 + lingering cooldown at 140 + ... small, not 150.
    assert gated <= 12, f"expected ~10 calls, got {gated}"
    # Both chat messages answered.
    assert results[60][0] and results[68][0], "chat ticks must think"
    # Arrival greeted.
    assert "arrived" in results[60][1] or results[60][1] == "someone spoke"

    reduction = 100 * (1 - gated / ungated)
    print(f"  PASS: call_reduction_on_realistic_session "
          f"({ungated} -> {gated} LLM calls, -{reduction:.0f}%)")


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: NPC Gate")
    print("=" * 60)

    test_alone_thinks_only_on_idle_interval()
    test_chat_always_thinks()
    test_player_arrival_thinks_immediately()
    test_lingering_player_respects_cooldown()
    test_distant_player_is_not_company()
    test_player_leaving_and_returning_regreets()
    test_call_reduction_on_realistic_session()

    print("\nAll NPC gate tests passed!")
