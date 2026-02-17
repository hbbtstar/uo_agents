"""Player state dataclass for UO world state."""

from dataclasses import dataclass, field


@dataclass
class PlayerState:
    """The player character's full state."""

    serial: int = 0
    name: str = ""
    body_id: int = 0
    x: int = 0
    y: int = 0
    z: int = 0
    direction: int = 0
    hits: int = 0
    hits_max: int = 0
    mana: int = 0
    mana_max: int = 0
    stamina: int = 0
    stamina_max: int = 0
    gold: int = 0
    weight: int = 0
    max_weight: int = 400
    str_val: int = 0
    dex_val: int = 0
    int_val: int = 0
    war_mode: bool = False
    is_dead: bool = False

    # Movement ACK tracking
    move_sequence: int = 0
    move_pending: int = 0  # number of unACKed moves

    @property
    def health_pct(self) -> float:
        if self.hits_max <= 0:
            return 1.0
        return self.hits / self.hits_max
