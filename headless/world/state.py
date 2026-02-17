"""Central game world model — updated by incoming packet handlers."""

import logging
import time
from dataclasses import dataclass, field

from .mobile import MobileEntity
from .item import ItemEntity
from .player import PlayerState

log = logging.getLogger(__name__)

# Known locations for matching (from agent_bridge.py)
KNOWN_LOCATIONS = {
    "Britain Forge": (1416, 1696, 20),
    "Britain Bank": (1438, 1690, 20),
    "The Salty Dog Tavern": (1420, 1710, 20),
    "Britain Market": (1400, 1700, 20),
    "Covetous Entrance": (2498, 916, 20),
    "Destard Entrance": (1176, 2637, 20),
    "Despise Entrance": (1296, 1082, 20),
    "Shame Entrance": (511, 1565, 20),
    "Britain Moongate": (1336, 1997, 20),
    "Britain Healer": (1454, 1694, 20),
    "Mining Cave": (2559, 488, 20),
}


class GameWorld:
    """Central world state model.

    Maintains all known mobiles, items, and player state.
    Updated by incoming packet dispatch.
    """

    def __init__(self):
        self.player = PlayerState()
        self.mobiles: dict[int, MobileEntity] = {}
        self.items: dict[int, ItemEntity] = {}
        self.recent_chat: list[dict] = []
        self.in_combat = False
        self.current_target: int | None = None
        self.last_damage_time: float = 0

    def update_mobile(self, serial: int, **kwargs):
        """Update or create a mobile entity."""
        if serial not in self.mobiles:
            self.mobiles[serial] = MobileEntity(serial=serial)
        mob = self.mobiles[serial]
        for k, v in kwargs.items():
            setattr(mob, k, v)

    def update_item(self, serial: int, **kwargs):
        """Update or create an item entity."""
        if serial not in self.items:
            self.items[serial] = ItemEntity(serial=serial)
        item = self.items[serial]
        for k, v in kwargs.items():
            setattr(item, k, v)

    def remove_entity(self, serial: int):
        """Remove a mobile or item by serial."""
        self.mobiles.pop(serial, None)
        self.items.pop(serial, None)

    def add_chat(self, speaker: str, text: str):
        """Add a chat message, keeping last 5."""
        if speaker and text and speaker != self.player.name:
            self.recent_chat.append({"speaker": speaker, "text": text})
            self.recent_chat = self.recent_chat[-5:]

    def get_location_name(self) -> str:
        """Determine named location from player coordinates."""
        x, y = self.player.x, self.player.y
        for name, (lx, ly, radius) in KNOWN_LOCATIONS.items():
            if abs(x - lx) < radius and abs(y - ly) < radius:
                return name
        return f"Britain ({x}, {y})"

    def distance_to(self, x: int, y: int) -> int:
        """Chebyshev distance from player to point."""
        return max(abs(self.player.x - x), abs(self.player.y - y))

    def direction_to(self, x: int, y: int) -> str:
        """Cardinal direction from player to point."""
        dx = x - self.player.x
        dy = y - self.player.y
        if abs(dx) > abs(dy):
            return "east" if dx > 0 else "west"
        else:
            return "south" if dy > 0 else "north"

    def nearby_mobiles(self, max_dist: int = 15) -> list[MobileEntity]:
        """Get mobiles within max_dist, excluding the player."""
        result = []
        for mob in self.mobiles.values():
            if mob.serial == self.player.serial:
                continue
            dist = self.distance_to(mob.x, mob.y)
            if dist <= max_dist:
                result.append(mob)
        return result

    def nearby_items(self, max_dist: int = 5, max_count: int = 10) -> list[ItemEntity]:
        """Get ground items within max_dist."""
        result = []
        for item in self.items.values():
            if not item.on_ground:
                continue
            dist = self.distance_to(item.x, item.y)
            if dist <= max_dist:
                result.append(item)
                if len(result) >= max_count:
                    break
        return result

    def get_backpack_items(self) -> list[ItemEntity]:
        """Get items in the player's backpack (container = player serial + 1 convention,
        or any item whose container serial matches known backpack)."""
        # Find the backpack (usually the first container item on the player)
        backpack_serial = None
        for item in self.items.values():
            if item.container == self.player.serial and item.layer == 21:  # backpack layer
                backpack_serial = item.serial
                break

        if backpack_serial is None:
            return []

        return [i for i in self.items.values() if i.container == backpack_serial]
