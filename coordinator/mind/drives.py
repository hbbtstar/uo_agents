"""
Drive Evaluator - evaluates urgency of fundamental drives from WorldState.

Drives represent the agent's fundamental motivations. Each drive has a
base urgency computed from world state, then weighted by the archetype's
drive_weights to produce a final priority ordering.
"""

from dataclasses import dataclass, field
from typing import Dict

from senses.world_state import WorldState


@dataclass
class DriveState:
    """Current urgency levels for all drives."""
    survival: float = 0.0
    wealth: float = 0.0
    power: float = 0.0
    social: float = 0.0
    exploration: float = 0.0

    def top_drive(self) -> str:
        """Return the name of the most urgent drive."""
        drives = {
            "survival": self.survival,
            "wealth": self.wealth,
            "power": self.power,
            "social": self.social,
            "exploration": self.exploration,
        }
        return max(drives, key=drives.get)

    def as_dict(self) -> Dict[str, float]:
        return {
            "survival": self.survival,
            "wealth": self.wealth,
            "power": self.power,
            "social": self.social,
            "exploration": self.exploration,
        }


class DriveEvaluator:
    """
    Evaluates drive urgency from WorldState, weighted by archetype preferences.

    Each drive's raw urgency is computed from world state signals, then
    multiplied by the archetype's weight for that drive.
    """

    def __init__(self, drive_weights: Dict[str, float]):
        self.weights = drive_weights

    def evaluate(self, state: WorldState) -> DriveState:
        """Evaluate all drives and return weighted urgency levels."""
        return DriveState(
            survival=self._eval_survival(state) * self.weights.get("survival", 0.5),
            wealth=self._eval_wealth(state) * self.weights.get("wealth", 0.5),
            power=self._eval_power(state) * self.weights.get("power", 0.5),
            social=self._eval_social(state) * self.weights.get("social", 0.5),
            exploration=self._eval_exploration(state) * self.weights.get("exploration", 0.5),
        )

    def _eval_survival(self, state: WorldState) -> float:
        """Survival urgency: high when health low or in danger."""
        urgency = 0.0

        # Low health is the primary survival signal
        if state.health_pct < 0.3:
            urgency = 1.0
        elif state.health_pct < 0.5:
            urgency = 0.7
        elif state.health_pct < 0.8:
            urgency = 0.3

        # In combat increases urgency
        if state.combat.in_combat:
            urgency = max(urgency, 0.5)

        # Being attacked
        if state.enemies_attacking:
            urgency = max(urgency, 0.8)

        return min(urgency, 1.0)

    def _eval_wealth(self, state: WorldState) -> float:
        """Wealth urgency: higher when gold is low or loot is available."""
        urgency = 0.2  # Base desire for gold

        # Low gold increases desire
        if state.inventory.gold < 100:
            urgency = 0.6
        elif state.inventory.gold < 500:
            urgency = 0.4

        # Nearby items/corpses to loot
        lootable = [i for i in state.nearby_items if i.get("is_corpse", False)]
        if lootable:
            urgency = max(urgency, 0.7)

        return min(urgency, 1.0)

    def _eval_power(self, state: WorldState) -> float:
        """Power urgency: desire to fight and grow stronger."""
        urgency = 0.3  # Base desire

        # Enemies nearby = opportunity for power
        if state.enemies_nearby and not state.combat.in_combat:
            urgency = 0.6

        # In combat, power drive is already being satisfied
        if state.combat.in_combat:
            urgency = 0.2

        return min(urgency, 1.0)

    def _eval_social(self, state: WorldState) -> float:
        """Social urgency: desire for interaction."""
        urgency = 0.1  # Low base

        # Players nearby
        if state.nearby_players:
            urgency = 0.4

        # Someone spoke to us
        if state.has_chat:
            urgency = 0.8

        return min(urgency, 1.0)

    def _eval_exploration(self, state: WorldState) -> float:
        """Exploration urgency: desire to see new places."""
        # Base exploration desire - increases when idle
        urgency = 0.3

        # Nothing happening nearby? Explore!
        if not state.enemies_nearby and not state.nearby_players and not state.has_chat:
            urgency = 0.6

        return min(urgency, 1.0)
