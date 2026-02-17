"""Mobile entity dataclass for UO world state."""

from dataclasses import dataclass, field


@dataclass
class MobileEntity:
    """A mobile entity (player, NPC, or monster) in the game world."""

    serial: int = 0
    body_id: int = 0
    name: str = ""
    x: int = 0
    y: int = 0
    z: int = 0
    direction: int = 0
    hue: int = 0
    notoriety: int = 0  # 1=innocent, 2=friend, 3=animal, 4=criminal, 5=enemy, 6=murderer, 7=invulnerable
    hits: int = 0
    hits_max: int = 0
    mana: int = 0
    mana_max: int = 0
    stamina: int = 0
    stamina_max: int = 0
    is_dead: bool = False

    @property
    def is_mobile(self) -> bool:
        """Serials 0x00000001-0x3FFFFFFF are mobiles."""
        return 0x00000001 <= self.serial <= 0x3FFFFFFF

    @property
    def is_hostile(self) -> bool:
        return self.notoriety in (4, 5, 6)

    @property
    def health_pct(self) -> float:
        if self.hits_max <= 0:
            return 1.0
        return self.hits / self.hits_max
