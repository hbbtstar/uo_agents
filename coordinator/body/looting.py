"""
Loot Controller - decides when and what to loot.

Checks for nearby items and corpses when out of combat.
Personality-driven: greed affects how eagerly the agent loots.
"""

from typing import Dict, Any, Optional, List

from senses.world_state import WorldState


class LootController:
    """
    Decides when to loot nearby items/corpses.

    Personality trait used:
    - greed (0-1): Higher = more eager to loot, wider loot radius
    """

    def __init__(self, personality_traits: Dict[str, float]):
        self.greed = personality_traits.get("greed", 0.5)
        # Greedier agents will loot from further away
        self.loot_radius = int(2 + self.greed * 3)  # 2 to 5 tiles

    def should_loot(self, state: WorldState) -> bool:
        """Should the agent attempt to loot right now?"""
        if state.combat.in_combat:
            return False

        lootable = self.get_lootable(state)
        return len(lootable) > 0

    def get_lootable(self, state: WorldState) -> List[Dict[str, Any]]:
        """Get list of lootable items/corpses within range."""
        results = []
        for item in state.nearby_items:
            dist = item.get("distance", 99)
            if dist > self.loot_radius:
                continue

            # Prioritize corpses (contain multiple items)
            if item.get("is_corpse", False):
                results.insert(0, item)
            else:
                results.append(item)

        return results

    def get_loot_command(self, state: WorldState) -> Optional[Dict[str, Any]]:
        """Get a loot command for the best target, or None."""
        lootable = self.get_lootable(state)
        if not lootable:
            return None

        target = lootable[0]
        return {
            "type": "loot",
            "serial": target.get("serial"),
            "target": target.get("name", "item"),
        }
