#!/usr/bin/env python3
"""
Test WorldState parsing from raw game state dicts.

Usage:
    python test_world_state.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from senses import WorldState, Mobile, CombatState, InventorySnapshot


def test_basic_parsing():
    """Test WorldState.from_game_state with a full game state dict."""
    raw = {
        "location": "Britain Forge",
        "position": {"x": 1416, "y": 1696, "z": 0},
        "health": 80,
        "max_health": 100,
        "mana": 50,
        "max_mana": 100,
        "stamina": 90,
        "max_stamina": 100,
        "nearby_players": [
            {"name": "Adventurer", "serial": 1001, "distance": 3, "notoriety": 1}
        ],
        "nearby_mobiles": [
            {"name": "Skeleton", "serial": 2001, "distance": 5, "notoriety": 6,
             "hits": 30, "hits_max": 50, "direction": "north"},
            {"name": "Guard", "serial": 3001, "distance": 8, "notoriety": 2},
        ],
        "nearby_items": [
            {"name": "iron ingot", "serial": 4001, "distance": 1, "is_corpse": False}
        ],
        "recent_chat": [
            {"speaker": "Adventurer", "text": "Hail!"}
        ],
        "combat": {
            "in_combat": True,
            "current_target": 2001,
            "attacking_me": [2001],
        },
        "inventory": {
            "gold": 500,
            "healing_potions": 3,
            "cure_potions": 1,
            "equipped_weapon": "Katana",
            "weight": 150,
            "max_weight": 400,
        },
    }

    state = WorldState.from_game_state(raw)

    # Vitals
    assert state.health == 80
    assert state.max_health == 100
    assert state.health_pct == 0.8
    assert state.mana_pct == 0.5

    # Position
    assert state.location == "Britain Forge"
    assert state.position["x"] == 1416

    # Nearby entities
    assert len(state.nearby_players) == 1
    assert state.nearby_players[0].name == "Adventurer"
    assert len(state.nearby_mobiles) == 2

    # Enemies
    enemies = state.enemies_nearby
    assert len(enemies) == 1
    assert enemies[0].name == "Skeleton"
    assert enemies[0].is_hostile

    # Enemies attacking us
    attackers = state.enemies_attacking
    assert len(attackers) == 1
    assert attackers[0].serial == 2001

    # Combat
    assert state.combat.in_combat is True
    assert state.combat.current_target == 2001

    # Inventory
    assert state.inventory.gold == 500
    assert state.inventory.healing_potions == 3
    assert state.inventory.equipped_weapon == "Katana"

    # Chat
    assert state.has_chat
    assert state.recent_chat[0]["speaker"] == "Adventurer"

    # Danger
    assert state.in_danger

    print("  PASS: basic_parsing")


def test_health_pct_edge_cases():
    """Test health_pct with zero max health."""
    state = WorldState.from_game_state({"max_health": 0, "health": 0})
    assert state.health_pct == 1.0  # Avoid division by zero

    state2 = WorldState.from_game_state({"max_health": 100, "health": 0})
    assert state2.health_pct == 0.0

    print("  PASS: health_pct_edge_cases")


def test_empty_state():
    """Test WorldState with minimal/empty raw dict."""
    state = WorldState.from_game_state({})

    assert state.health == 0
    assert state.max_health == 0
    assert state.health_pct == 1.0
    assert state.location == ""
    assert len(state.nearby_players) == 0
    assert len(state.nearby_mobiles) == 0
    assert len(state.enemies_nearby) == 0
    assert len(state.enemies_attacking) == 0
    assert state.combat.in_combat is False
    assert state.inventory.gold == 0
    assert not state.has_chat
    assert not state.in_danger

    print("  PASS: empty_state")


def test_mobile_properties():
    """Test Mobile dataclass properties."""
    hostile = Mobile(name="Skeleton", serial=1, distance=3, notoriety=6,
                     hits=10, hits_max=50)
    assert hostile.is_hostile
    assert hostile.is_monster
    assert hostile.health_pct == 0.2

    friendly = Mobile(name="Guard", serial=2, distance=5, notoriety=2)
    assert not friendly.is_hostile
    assert not friendly.is_monster

    dead = Mobile(name="Corpse", serial=3, distance=1, notoriety=6, is_dead=True)
    assert dead.is_dead

    # Dead mobiles should NOT appear in enemies_nearby
    raw = {
        "nearby_mobiles": [
            {"name": "Skeleton", "serial": 1, "distance": 3, "notoriety": 6, "is_dead": True},
            {"name": "Orc", "serial": 2, "distance": 5, "notoriety": 5},
        ]
    }
    state = WorldState.from_game_state(raw)
    enemies = state.enemies_nearby
    assert len(enemies) == 1
    assert enemies[0].name == "Orc"

    print("  PASS: mobile_properties")


def test_no_combat_no_inventory():
    """Test WorldState when combat and inventory dicts are missing."""
    raw = {
        "health": 100,
        "max_health": 100,
    }
    state = WorldState.from_game_state(raw)

    assert state.combat.in_combat is False
    assert state.combat.attacking_me == []
    assert state.inventory.gold == 0
    assert state.inventory.healing_potions == 0

    print("  PASS: no_combat_no_inventory")


def test_friendlies_nearby():
    """Test friendlies_nearby includes players and non-hostile mobiles."""
    raw = {
        "nearby_players": [
            {"name": "Player1", "serial": 100, "distance": 3, "notoriety": 1},
        ],
        "nearby_mobiles": [
            {"name": "Vendor", "serial": 200, "distance": 4, "notoriety": 2},
            {"name": "Orc", "serial": 300, "distance": 6, "notoriety": 5},
        ],
    }
    state = WorldState.from_game_state(raw)
    friendlies = state.friendlies_nearby
    names = [f.name for f in friendlies]
    assert "Player1" in names
    assert "Vendor" in names
    assert "Orc" not in names

    print("  PASS: friendlies_nearby")


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: WorldState")
    print("=" * 60)

    test_basic_parsing()
    test_health_pct_edge_cases()
    test_empty_state()
    test_mobile_properties()
    test_no_combat_no_inventory()
    test_friendlies_nearby()

    print("\nAll WorldState tests passed!")
