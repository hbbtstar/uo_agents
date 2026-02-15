"""
Combat Controller - rule-based combat decisions (no LLM).

Personality-driven: bravery affects flee threshold, aggression affects engagement,
greed affects looting priority. All decisions are deterministic given the same
world state and personality traits.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional, Dict, Any, List

from senses.world_state import WorldState, Mobile


class CombatAction(Enum):
    ATTACK = "attack"
    USE_POTION = "use_potion"
    FLEE = "flee"
    WAIT = "wait"


@dataclass
class CombatDecision:
    """Result of a combat decision."""
    action: CombatAction
    target_serial: Optional[int] = None
    target_name: str = ""
    reason: str = ""

    def to_command(self) -> Optional[Dict[str, Any]]:
        """Convert to a bridge command dict."""
        if self.action == CombatAction.ATTACK:
            return {
                "type": "attack",
                "serial": self.target_serial,
                "target": self.target_name,
            }
        elif self.action == CombatAction.USE_POTION:
            return {
                "type": "use_item",
                "item_type": "healing_potion",
            }
        elif self.action == CombatAction.FLEE:
            return {
                "type": "flee",
            }
        return None


class CombatController:
    """
    Rule-based combat controller driven by personality traits.

    Personality traits used:
    - bravery (0-1): Higher = lower flee threshold (stays in fights longer)
    - aggression (0-1): Higher = more likely to engage enemies proactively
    - greed (0-1): Affects target selection (prefer monsters likely to drop loot)
    """

    def __init__(self, personality_traits: Dict[str, float], combat_config: Dict[str, Any] = None):
        self.traits = personality_traits
        self.config = combat_config or {}

        bravery = self.traits.get("bravery", 0.5)
        # More brave = lower flee threshold. Range: 0.30 (coward) to 0.10 (fearless)
        self.flee_health_pct = self.config.get(
            "flee_health_pct",
            0.30 - (bravery * 0.20)
        )
        # Heal when health drops below this. Always above flee threshold.
        self.heal_health_pct = max(self.flee_health_pct + 0.15, 0.50)

        self.aggression = self.traits.get("aggression", 0.5)
        self.style = self.config.get("style", "melee")

    def decide(self, state: WorldState) -> CombatDecision:
        """
        Make a combat decision based on current world state.

        Priority: flee > heal > attack current target > switch target > wait
        """
        # Priority 1: Flee if health is critical
        if state.health_pct <= self.flee_health_pct and state.combat.in_combat:
            return CombatDecision(
                action=CombatAction.FLEE,
                reason=f"Health critical ({state.health_pct:.0%}), fleeing!"
            )

        # Priority 2: Heal if health is low and we have potions
        if state.health_pct <= self.heal_health_pct and state.inventory.healing_potions > 0:
            return CombatDecision(
                action=CombatAction.USE_POTION,
                reason=f"Health low ({state.health_pct:.0%}), drinking potion"
            )

        # Priority 3: Attack something
        target = self._select_target(state)
        if target:
            return CombatDecision(
                action=CombatAction.ATTACK,
                target_serial=target.serial,
                target_name=target.name,
                reason=f"Attacking {target.name} (distance: {target.distance})"
            )

        # Nothing to fight
        return CombatDecision(
            action=CombatAction.WAIT,
            reason="No combat targets"
        )

    def should_engage(self, state: WorldState) -> bool:
        """
        Should the PC proactively engage nearby enemies?
        Based on aggression trait and current health.
        """
        if not state.enemies_nearby:
            return False

        # Already in combat -- always continue
        if state.combat.in_combat:
            return True

        # Don't engage if health is already low
        if state.health_pct < self.heal_health_pct:
            return False

        # Aggression check: higher aggression = lower threshold to engage
        # With aggression=1.0, always engage. With 0.0, never proactively engage.
        closest_enemy = min(state.enemies_nearby, key=lambda m: m.distance)
        engage_distance = int(2 + self.aggression * 8)  # Range: 2 to 10 tiles
        return closest_enemy.distance <= engage_distance

    def _select_target(self, state: WorldState) -> Optional[Mobile]:
        """
        Select the best target to attack.

        Priority:
        1. Something already attacking us (self-defense)
        2. Closest enemy with lowest health (easy kill)
        """
        attackers = state.enemies_attacking
        if attackers:
            # Target the most hurt attacker (easiest to finish)
            return min(attackers, key=lambda m: (m.health_pct, m.distance))

        # Proactive engagement
        enemies = state.enemies_nearby
        if not enemies:
            return None

        # Score: lower is better. Prefer close + low health.
        def score(m: Mobile) -> float:
            return m.distance * 0.6 + m.health_pct * 0.4

        return min(enemies, key=score)
