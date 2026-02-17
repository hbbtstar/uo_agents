"""Item entity dataclass for UO world state."""

from dataclasses import dataclass


@dataclass
class ItemEntity:
    """An item in the game world (ground, equipped, or in container)."""

    serial: int = 0
    item_id: int = 0  # graphic/artwork ID
    name: str = ""
    x: int = 0
    y: int = 0
    z: int = 0
    amount: int = 1
    hue: int = 0
    container: int = 0  # serial of parent container (0 = on ground)
    layer: int = 0  # equipment layer if equipped

    @property
    def is_item(self) -> bool:
        """Serials 0x40000000-0x7FFFFFFF are items."""
        return 0x40000000 <= self.serial <= 0x7FFFFFFF

    @property
    def on_ground(self) -> bool:
        return self.container == 0

    @property
    def is_corpse(self) -> bool:
        return self.item_id in (0x2006,)  # corpse graphic
