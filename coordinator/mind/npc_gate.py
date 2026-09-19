"""
NPC Gate - decides whether an NPC tick is worth an LLM call.

NPCs used to think every tick, unconditionally. Measured against the real
decision prompt, ~83% of those calls spent ~2.5s of CPU prefill to produce
the single word "WAIT" for a character standing alone. Four NPCs on a 2s
tick put a full round at ~8s, four times over budget.

This gate mirrors what the PC path already does: rules decide *whether* to
think, the LLM decides *what*. An NPC thinks when:

  1. Someone spoke        -- always. Both bridges clear recent_chat after
                             each tick, so this fires once per message.
  2. A player arrived     -- a name within social_distance that was not
                             there last tick. Greeting opportunity.
  3. A player is lingering -- someone still nearby and social_cooldown has
                             elapsed since the last think. Keeps a
                             conversation alive without a call every 2s.
  4. Idle interval passed -- nobody around, but idle_interval has elapsed.
                             Preserves "alone and bored -> wander to the
                             tavern" without paying for it every tick.

Everything else is a free WAIT.
"""

import time
from typing import Any, Dict, Optional, Set, Tuple


class NpcGate:
    """Per-agent throttle for NPC LLM calls."""

    def __init__(
        self,
        social_cooldown: float = 20.0,
        idle_interval: float = 60.0,
        social_distance: int = 5,
    ):
        """
        Args:
            social_cooldown: Seconds between thinks while a player lingers
                             nearby with nothing new happening.
            idle_interval:   Seconds between thinks when nobody is around.
                             Matches the PC LLMPlanner interval.
            social_distance: Tiles within which a player counts as company.
                             Matches the "nearby" band in Agent.perceive().
        """
        self.social_cooldown = social_cooldown
        self.idle_interval = idle_interval
        self.social_distance = social_distance

        self.last_think: Optional[float] = None  # None = never thought
        self._seen_players: Set[str] = set()

    def should_think(
        self, game_state: Dict[str, Any], now: Optional[float] = None
    ) -> Tuple[bool, str]:
        """
        Returns (think, reason). The reason is for logs, so it is possible
        to see *why* an NPC did or did not spend a call.
        """
        now = time.time() if now is None else now
        # A fresh NPC has never thought: treat that as infinitely long ago
        # rather than as "epoch", so the first tick always thinks.
        since = float("inf") if self.last_think is None else now - self.last_think

        # 1. Chat is edge-triggered and always answered.
        if game_state.get("recent_chat"):
            return True, "someone spoke"

        nearby = {
            p.get("name", "")
            for p in game_state.get("nearby_players", [])
            if p.get("distance", 0) <= self.social_distance and p.get("name")
        }
        arrived = nearby - self._seen_players
        self._seen_players = nearby

        # 2. New company is worth a greeting regardless of cooldown.
        if arrived:
            return True, f"{', '.join(sorted(arrived))} arrived"

        # 3. Lingering company gets periodic attention.
        if nearby:
            if since >= self.social_cooldown:
                return True, "company nearby, cooldown elapsed"
            return False, f"company nearby, cooldown ({since:.0f}s < {self.social_cooldown:.0f}s)"

        # 4. Alone: occasional ambient think so NPCs still wander.
        if since >= self.idle_interval:
            return True, "idle interval elapsed"
        return False, f"alone, idle ({since:.0f}s < {self.idle_interval:.0f}s)"

    def mark_thought(self, now: Optional[float] = None) -> None:
        """Record that an LLM call was made."""
        self.last_think = time.time() if now is None else now
