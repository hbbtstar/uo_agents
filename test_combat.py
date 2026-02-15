#!/usr/bin/env python3
"""
Test CombatController - rule-based combat decisions.

Usage:
    python test_combat.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from senses import WorldState
from body.combat import CombatController, CombatAction


def make_state(**overrides) -> WorldState:
    """Helper to build a WorldState with defaults."""
    raw = {
        "health": 100,
        "max_health": 100,
        "mana": 50,
        "max_mana": 100,
        "stamina": 100,
        "max_stamina": 100,
        "location": "Dungeon",
        "position": {"x": 100, "y": 100, "z": 0},
        "nearby_players": [],
        "nearby_mobiles": [],
        "nearby_items": [],
        "recent_chat": [],
        "combat": {"in_combat": False, "current_target": None, "attacking_me": []},
        "inventory": {
            "gold": 100,
            "healing_potions": 3,
            "cure_potions": 1,
            "equipped_weapon": "Katana",
            "weight": 100,
            "max_weight": 400,
        },
    }
    raw.update(overrides)
    return WorldState.from_game_state(raw)


def test_attack_closest_enemy():
    """Should attack nearest hostile when healthy."""
    traits = {"bravery": 0.5, "aggression": 0.7}
    controller = CombatController(traits)

    state = make_state(
        nearby_mobiles=[
            {"name": "Orc", "serial": 1, "distance": 8, "notoriety": 5,
             "hits": 40, "hits_max": 50},
            {"name": "Skeleton", "serial": 2, "distance": 3, "notoriety": 6,
             "hits": 30, "hits_max": 50},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": []},
    )

    decision = controller.decide(state)
    assert decision.action == CombatAction.ATTACK
    # Skeleton is closer and lower health, should be preferred
    assert decision.target_serial == 2
    print("  PASS: attack_closest_enemy")


def test_prioritize_attackers():
    """Should prioritize enemies that are attacking us."""
    traits = {"bravery": 0.5, "aggression": 0.5}
    controller = CombatController(traits)

    state = make_state(
        nearby_mobiles=[
            {"name": "Orc", "serial": 1, "distance": 3, "notoriety": 5,
             "hits": 40, "hits_max": 50},
            {"name": "Skeleton", "serial": 2, "distance": 1, "notoriety": 6,
             "hits": 20, "hits_max": 50},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": [1]},
    )

    decision = controller.decide(state)
    assert decision.action == CombatAction.ATTACK
    assert decision.target_serial == 1  # Orc is attacking us
    print("  PASS: prioritize_attackers")


def test_flee_at_critical_health():
    """Should flee when health drops below flee threshold."""
    # Brave warrior: flee_health_pct = 0.30 - (0.8 * 0.20) = 0.14
    traits = {"bravery": 0.8, "aggression": 0.7}
    controller = CombatController(traits)
    assert abs(controller.flee_health_pct - 0.14) < 0.01

    state = make_state(
        health=10,
        max_health=100,
        nearby_mobiles=[
            {"name": "Dragon", "serial": 1, "distance": 2, "notoriety": 6,
             "hits": 500, "hits_max": 500},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": [1]},
    )

    decision = controller.decide(state)
    assert decision.action == CombatAction.FLEE
    print("  PASS: flee_at_critical_health")


def test_coward_flees_earlier():
    """Coward (low bravery) should flee at higher health."""
    # Coward: flee_health_pct = 0.30 - (0.1 * 0.20) = 0.28
    traits = {"bravery": 0.1, "aggression": 0.3}
    controller = CombatController(traits)
    assert abs(controller.flee_health_pct - 0.28) < 0.01

    state = make_state(
        health=25,
        max_health=100,
        nearby_mobiles=[
            {"name": "Skeleton", "serial": 1, "distance": 2, "notoriety": 6,
             "hits": 30, "hits_max": 50},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": [1]},
    )

    decision = controller.decide(state)
    assert decision.action == CombatAction.FLEE
    print("  PASS: coward_flees_earlier")


def test_heal_below_threshold():
    """Should use potion when health is low but above flee."""
    traits = {"bravery": 0.5, "aggression": 0.5}
    controller = CombatController(traits)

    state = make_state(
        health=40,
        max_health=100,
        inventory={
            "gold": 100, "healing_potions": 2, "cure_potions": 0,
            "equipped_weapon": "Katana", "weight": 100, "max_weight": 400,
        },
        nearby_mobiles=[
            {"name": "Skeleton", "serial": 1, "distance": 5, "notoriety": 6,
             "hits": 30, "hits_max": 50},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": []},
    )

    decision = controller.decide(state)
    assert decision.action == CombatAction.USE_POTION
    print("  PASS: heal_below_threshold")


def test_no_potions_attack_instead():
    """Should attack if low health but no potions (and above flee)."""
    traits = {"bravery": 0.8, "aggression": 0.7}
    controller = CombatController(traits)

    state = make_state(
        health=40,
        max_health=100,
        inventory={
            "gold": 100, "healing_potions": 0, "cure_potions": 0,
            "equipped_weapon": "Katana", "weight": 100, "max_weight": 400,
        },
        nearby_mobiles=[
            {"name": "Skeleton", "serial": 1, "distance": 3, "notoriety": 6,
             "hits": 10, "hits_max": 50},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": [1]},
    )

    decision = controller.decide(state)
    assert decision.action == CombatAction.ATTACK
    print("  PASS: no_potions_attack_instead")


def test_should_engage_aggressive():
    """Aggressive PC should proactively engage enemies."""
    traits = {"bravery": 0.7, "aggression": 0.9}
    controller = CombatController(traits)

    state = make_state(
        nearby_mobiles=[
            {"name": "Orc", "serial": 1, "distance": 6, "notoriety": 5,
             "hits": 40, "hits_max": 50},
        ],
    )

    assert controller.should_engage(state) is True
    print("  PASS: should_engage_aggressive")


def test_should_not_engage_passive():
    """Passive PC should not engage unless enemies are very close."""
    traits = {"bravery": 0.3, "aggression": 0.1}
    controller = CombatController(traits)

    state = make_state(
        nearby_mobiles=[
            {"name": "Orc", "serial": 1, "distance": 6, "notoriety": 5,
             "hits": 40, "hits_max": 50},
        ],
    )

    assert controller.should_engage(state) is False
    print("  PASS: should_not_engage_passive")


def test_no_enemies_wait():
    """Should wait when no enemies around."""
    traits = {"bravery": 0.5, "aggression": 0.5}
    controller = CombatController(traits)

    state = make_state()
    decision = controller.decide(state)
    assert decision.action == CombatAction.WAIT
    print("  PASS: no_enemies_wait")


def test_combat_decision_to_command():
    """Test CombatDecision.to_command() conversion."""
    from body.combat import CombatDecision

    attack = CombatDecision(action=CombatAction.ATTACK, target_serial=123, target_name="Orc")
    cmd = attack.to_command()
    assert cmd["type"] == "attack"
    assert cmd["serial"] == 123

    heal = CombatDecision(action=CombatAction.USE_POTION)
    cmd = heal.to_command()
    assert cmd["type"] == "use_item"

    flee = CombatDecision(action=CombatAction.FLEE)
    cmd = flee.to_command()
    assert cmd["type"] == "flee"

    wait = CombatDecision(action=CombatAction.WAIT)
    assert wait.to_command() is None

    print("  PASS: combat_decision_to_command")


def test_config_override_flee_threshold():
    """Combat config should be able to override the flee threshold."""
    traits = {"bravery": 0.5}
    config = {"flee_health_pct": 0.10, "style": "melee"}
    controller = CombatController(traits, combat_config=config)

    assert controller.flee_health_pct == 0.10
    assert controller.style == "melee"
    print("  PASS: config_override_flee_threshold")


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: CombatController")
    print("=" * 60)

    test_attack_closest_enemy()
    test_prioritize_attackers()
    test_flee_at_critical_health()
    test_coward_flees_earlier()
    test_heal_below_threshold()
    test_no_potions_attack_instead()
    test_should_engage_aggressive()
    test_should_not_engage_passive()
    test_no_enemies_wait()
    test_combat_decision_to_command()
    test_config_override_flee_threshold()

    print("\nAll CombatController tests passed!")
