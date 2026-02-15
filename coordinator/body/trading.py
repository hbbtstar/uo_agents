"""
Trading Controller - manages buying and selling at NPC vendors.

Handles vendor interactions, price awareness, and inventory management
for buying supplies and selling loot.
"""

from typing import Dict, Any, Optional, List

from senses.world_state import WorldState


class TradingController:
    """
    Manages buying and selling at NPC vendors.

    Personality trait used:
    - greed (0-1): Higher = harder to convince to spend gold, more eager to sell
    """

    # Items the agent should buy when low
    BUY_THRESHOLDS = {
        "healing_potions": 5,  # Buy if below this count
        "cure_potions": 2,
    }

    # Approximate vendor prices
    PRICES = {
        "healing_potion": 30,
        "cure_potion": 20,
    }

    def __init__(self, personality_traits: Dict[str, float] = None):
        self.traits = personality_traits or {}
        self.greed = self.traits.get("greed", 0.5)

    def should_buy_supplies(self, state: WorldState) -> bool:
        """Should the agent buy supplies?"""
        if state.combat.in_combat:
            return False

        # Check potion levels
        if state.inventory.healing_potions < self.BUY_THRESHOLDS["healing_potions"]:
            # Greedier agents only buy when really low
            threshold = max(1, int(self.BUY_THRESHOLDS["healing_potions"] * (1 - self.greed * 0.5)))
            if state.inventory.healing_potions < threshold:
                return self._can_afford(state, "healing_potion")

        return False

    def should_sell(self, state: WorldState) -> bool:
        """Should the agent sell items?"""
        if state.combat.in_combat:
            return False

        # Sell when inventory is heavy
        if state.inventory.max_weight > 0:
            weight_pct = state.inventory.weight / state.inventory.max_weight
            # Greedier agents sell more eagerly (lower threshold)
            sell_threshold = 0.8 - (self.greed * 0.2)  # 0.6 to 0.8
            return weight_pct >= sell_threshold

        return False

    def get_buy_command(self, state: WorldState) -> Optional[Dict[str, Any]]:
        """Get a buy command for needed supplies."""
        if state.inventory.healing_potions < self.BUY_THRESHOLDS["healing_potions"]:
            return {
                "type": "buy",
                "item": "healing_potion",
                "quantity": self.BUY_THRESHOLDS["healing_potions"] - state.inventory.healing_potions,
            }
        return None

    def get_sell_command(self, state: WorldState) -> Optional[Dict[str, Any]]:
        """Get a sell command for excess items."""
        return {
            "type": "sell",
            "item": "excess_loot",
        }

    def _can_afford(self, state: WorldState, item: str) -> bool:
        """Check if the agent can afford an item."""
        price = self.PRICES.get(item, 50)
        return state.inventory.gold >= price
