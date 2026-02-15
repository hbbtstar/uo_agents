"""
World State - structured representation of the game world as perceived by an agent.

Converts raw game state dicts (from the bridge) into typed dataclasses with
computed properties like health_pct, enemies_nearby, enemies_attacking.
"""

from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional


# UO Notoriety values
NOTORIETY_INNOCENT = 1
NOTORIETY_FRIEND = 2
NOTORIETY_ANIMAL = 3
NOTORIETY_CRIMINAL = 4
NOTORIETY_ENEMY = 5
NOTORIETY_MURDERER = 6
NOTORIETY_INVULNERABLE = 7

HOSTILE_NOTORIETIES = {NOTORIETY_CRIMINAL, NOTORIETY_ENEMY, NOTORIETY_MURDERER}


@dataclass
class Mobile:
    """A mobile (player, NPC, or monster) in the world."""
    name: str
    serial: int
    distance: int
    notoriety: int = 0
    direction: str = ""
    hits: int = 0
    hits_max: int = 0
    is_dead: bool = False

    @property
    def health_pct(self) -> float:
        if self.hits_max <= 0:
            return 1.0
        return self.hits / self.hits_max

    @property
    def is_hostile(self) -> bool:
        return self.notoriety in HOSTILE_NOTORIETIES

    @property
    def is_monster(self) -> bool:
        return self.notoriety in {NOTORIETY_CRIMINAL, NOTORIETY_ENEMY, NOTORIETY_MURDERER}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Mobile":
        return cls(
            name=d.get("name", "Unknown"),
            serial=d.get("serial", 0),
            distance=d.get("distance", 0),
            notoriety=d.get("notoriety", 0),
            direction=d.get("direction", ""),
            hits=d.get("hits", 0),
            hits_max=d.get("hits_max", 0),
            is_dead=d.get("is_dead", False),
        )


@dataclass
class CombatState:
    """Current combat state of the agent."""
    in_combat: bool = False
    current_target: Optional[int] = None  # serial of current target
    attacking_me: List[int] = field(default_factory=list)  # serials of attackers

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "CombatState":
        if not d:
            return cls()
        return cls(
            in_combat=d.get("in_combat", False),
            current_target=d.get("current_target"),
            attacking_me=d.get("attacking_me", []),
        )


@dataclass
class InventorySnapshot:
    """Snapshot of agent's inventory state."""
    gold: int = 0
    healing_potions: int = 0
    cure_potions: int = 0
    equipped_weapon: str = ""
    weight: int = 0
    max_weight: int = 400

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "InventorySnapshot":
        if not d:
            return cls()
        return cls(
            gold=d.get("gold", 0),
            healing_potions=d.get("healing_potions", 0),
            cure_potions=d.get("cure_potions", 0),
            equipped_weapon=d.get("equipped_weapon", ""),
            weight=d.get("weight", 0),
            max_weight=d.get("max_weight", 400),
        )


@dataclass
class WorldState:
    """
    Complete world state as perceived by an agent.

    Created from raw game state dict via from_game_state() factory.
    Provides computed properties for quick decision-making.
    """
    # Agent vitals
    health: int = 0
    max_health: int = 0
    mana: int = 0
    max_mana: int = 0
    stamina: int = 0
    max_stamina: int = 0

    # Position
    location: str = ""
    position: Dict[str, int] = field(default_factory=dict)

    # Nearby entities
    nearby_players: List[Mobile] = field(default_factory=list)
    nearby_mobiles: List[Mobile] = field(default_factory=list)
    nearby_items: List[Dict[str, Any]] = field(default_factory=list)

    # Chat
    recent_chat: List[Dict[str, str]] = field(default_factory=list)

    # Combat & inventory
    combat: CombatState = field(default_factory=CombatState)
    inventory: InventorySnapshot = field(default_factory=InventorySnapshot)

    # --- Computed properties ---

    @property
    def health_pct(self) -> float:
        if self.max_health <= 0:
            return 1.0
        return self.health / self.max_health

    @property
    def mana_pct(self) -> float:
        if self.max_mana <= 0:
            return 1.0
        return self.mana / self.max_mana

    @property
    def stamina_pct(self) -> float:
        if self.max_stamina <= 0:
            return 1.0
        return self.stamina / self.max_stamina

    @property
    def enemies_nearby(self) -> List[Mobile]:
        """All hostile mobiles nearby."""
        return [m for m in self.nearby_mobiles if m.is_hostile and not m.is_dead]

    @property
    def enemies_attacking(self) -> List[Mobile]:
        """Mobiles currently attacking us."""
        attacker_serials = set(self.combat.attacking_me)
        return [m for m in self.nearby_mobiles if m.serial in attacker_serials]

    @property
    def friendlies_nearby(self) -> List[Mobile]:
        """Non-hostile mobiles and players nearby."""
        friendly_mobiles = [m for m in self.nearby_mobiles if not m.is_hostile]
        return self.nearby_players + friendly_mobiles

    @property
    def in_danger(self) -> bool:
        """True if in combat or health is critically low."""
        return self.combat.in_combat or self.health_pct < 0.3

    @property
    def has_chat(self) -> bool:
        return len(self.recent_chat) > 0

    @classmethod
    def from_game_state(cls, raw: Dict[str, Any]) -> "WorldState":
        """Factory: build WorldState from a raw game state dict."""
        nearby_players = [
            Mobile.from_dict(p) for p in raw.get("nearby_players", [])
        ]
        nearby_mobiles = [
            Mobile.from_dict(m) for m in raw.get("nearby_mobiles", [])
        ]

        pos = raw.get("position", {})

        return cls(
            health=raw.get("health", 0),
            max_health=raw.get("max_health", 0),
            mana=raw.get("mana", 0),
            max_mana=raw.get("max_mana", 0),
            stamina=raw.get("stamina", 0),
            max_stamina=raw.get("max_stamina", 0),
            location=raw.get("location", ""),
            position={"x": pos.get("x", 0), "y": pos.get("y", 0), "z": pos.get("z", 0)},
            nearby_players=nearby_players,
            nearby_mobiles=nearby_mobiles,
            nearby_items=raw.get("nearby_items", []),
            recent_chat=raw.get("recent_chat", []),
            combat=CombatState.from_dict(raw.get("combat")),
            inventory=InventorySnapshot.from_dict(raw.get("inventory")),
        )
