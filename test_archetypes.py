#!/usr/bin/env python3
"""
Test archetype loading and drive evaluation across different PC types.

Verifies that warrior, crafter, explorer, and socializer produce
distinct drive priorities and behaviors.

Usage:
    python test_archetypes.py
"""

import sys
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from agents import Agent
from senses import WorldState
from body.combat import CombatController
from body.crafting import CraftingController
from body.trading import TradingController
from mind.drives import DriveEvaluator
from mind.goals import GoalManager
from mind.llm_planner import LLMPlanner


ARCHETYPE_DIR = Path(__file__).parent / "config" / "archetypes"


def load_archetype(name: str) -> dict:
    """Load an archetype config from YAML."""
    path = ARCHETYPE_DIR / f"{name}.yaml"
    with open(path) as f:
        return yaml.safe_load(f)


def make_state(**overrides) -> WorldState:
    raw = {
        "health": 100, "max_health": 100,
        "mana": 50, "max_mana": 100,
        "stamina": 100, "max_stamina": 100,
        "location": "Britain Bank", "position": {"x": 1438, "y": 1690, "z": 0},
        "nearby_players": [], "nearby_mobiles": [],
        "nearby_items": [], "recent_chat": [],
        "combat": {"in_combat": False, "current_target": None, "attacking_me": []},
        "inventory": {"gold": 100, "healing_potions": 3, "cure_potions": 0,
                       "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
    }
    raw.update(overrides)
    return WorldState.from_game_state(raw)


def test_all_archetypes_load():
    """All 4 archetypes should load from YAML."""
    for name in ["warrior", "crafter", "explorer", "socializer"]:
        config = load_archetype(name)
        assert config["agent_type"] == "pc"
        assert config["archetype"] == name
        assert "personality_traits" in config
        assert "drive_weights" in config
        assert "goals" in config
        print(f"  Loaded {name}: {config['name']}")

    print("  PASS: all_archetypes_load")


def test_warrior_drives():
    """Warrior should prioritize power and survival."""
    config = load_archetype("warrior")
    evaluator = DriveEvaluator(config["drive_weights"])

    # Idle state: power/exploration should dominate
    state = make_state()
    drives = evaluator.evaluate(state)
    assert drives.power > drives.social
    assert drives.exploration > drives.social

    # In combat: survival should spike
    state = make_state(
        health=40, max_health=100,
        combat={"in_combat": True, "current_target": None, "attacking_me": [1]},
        nearby_mobiles=[{"name": "Orc", "serial": 1, "distance": 2, "notoriety": 5}],
    )
    drives = evaluator.evaluate(state)
    assert drives.survival > drives.wealth
    assert drives.top_drive() == "survival"

    print("  PASS: warrior_drives")


def test_crafter_drives():
    """Crafter should prioritize wealth over power."""
    config = load_archetype("crafter")
    evaluator = DriveEvaluator(config["drive_weights"])

    state = make_state()
    drives = evaluator.evaluate(state)
    assert drives.wealth > drives.power
    assert drives.wealth > drives.social

    print("  PASS: crafter_drives")


def test_explorer_drives():
    """Explorer should have high exploration drive when idle."""
    config = load_archetype("explorer")
    evaluator = DriveEvaluator(config["drive_weights"])

    # Idle, nothing happening
    state = make_state()
    drives = evaluator.evaluate(state)
    assert drives.top_drive() == "exploration"

    print("  PASS: explorer_drives")


def test_socializer_drives():
    """Socializer should prioritize social when players nearby."""
    config = load_archetype("socializer")
    evaluator = DriveEvaluator(config["drive_weights"])

    # Players nearby
    state = make_state(
        nearby_players=[{"name": "Adventurer", "serial": 1, "distance": 3, "notoriety": 1}],
    )
    drives = evaluator.evaluate(state)
    assert drives.social > drives.power

    # Chat happening
    state = make_state(
        nearby_players=[{"name": "Adventurer", "serial": 1, "distance": 3, "notoriety": 1}],
        recent_chat=[{"speaker": "Adventurer", "text": "Hello!"}],
    )
    drives = evaluator.evaluate(state)
    assert drives.top_drive() == "social"

    print("  PASS: socializer_drives")


def test_combat_personality_differences():
    """Different archetypes should have different flee thresholds."""
    warrior = load_archetype("warrior")
    crafter = load_archetype("crafter")
    socializer = load_archetype("socializer")

    w_ctrl = CombatController(warrior["personality_traits"], warrior.get("combat", {}))
    c_ctrl = CombatController(crafter["personality_traits"], crafter.get("combat", {}))
    s_ctrl = CombatController(socializer["personality_traits"], socializer.get("combat", {}))

    # Warrior stays in fights longest (lowest flee threshold)
    assert w_ctrl.flee_health_pct < c_ctrl.flee_health_pct
    assert w_ctrl.flee_health_pct < s_ctrl.flee_health_pct

    # Socializer flees earliest (highest flee threshold)
    assert s_ctrl.flee_health_pct >= c_ctrl.flee_health_pct

    print(f"  Warrior flee@{w_ctrl.flee_health_pct:.0%}, "
          f"Crafter flee@{c_ctrl.flee_health_pct:.0%}, "
          f"Socializer flee@{s_ctrl.flee_health_pct:.0%}")
    print("  PASS: combat_personality_differences")


def test_goal_drive_mapping():
    """Goals should map to appropriate drives."""
    warrior = load_archetype("warrior")
    goal_mgr = GoalManager(warrior["goals"])

    for g in goal_mgr.goals:
        assert g.drive != "", f"Goal '{g.name}' has no drive mapping"

    # "Grow stronger through combat" -> power
    combat_goal = [g for g in goal_mgr.goals if "combat" in g.name.lower()][0]
    assert combat_goal.drive == "power"

    # "Accumulate gold" -> wealth
    gold_goal = [g for g in goal_mgr.goals if "gold" in g.name.lower()][0]
    assert gold_goal.drive == "wealth"

    print("  PASS: goal_drive_mapping")


def test_crafting_controller():
    """Crafter should detect valid crafting locations."""
    config = load_archetype("crafter")
    craft_ctrl = CraftingController(
        skills=config.get("skills", []),
        personality_traits=config["personality_traits"],
    )

    # At the forge: can craft
    state = make_state(location="Britain Forge")
    # Crafter has mining and blacksmithing skills
    assert craft_ctrl.can_craft(state)
    assert craft_ctrl.get_craft_skill(state) == "blacksmithing"

    # At the bank: can't craft
    state = make_state(location="Britain Bank")
    assert not craft_ctrl.can_craft(state)

    print("  PASS: crafting_controller")


def test_trading_controller():
    """Trading controller should detect need for supplies."""
    config = load_archetype("warrior")
    trade_ctrl = TradingController(personality_traits=config["personality_traits"])

    # Low potions, has gold
    state = make_state(
        inventory={"gold": 200, "healing_potions": 1, "cure_potions": 0,
                    "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
    )
    assert trade_ctrl.should_buy_supplies(state)

    # Plenty of potions
    state = make_state(
        inventory={"gold": 200, "healing_potions": 10, "cure_potions": 5,
                    "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
    )
    assert not trade_ctrl.should_buy_supplies(state)

    print("  PASS: trading_controller")


def test_llm_planner_prompt():
    """LLM planner should build a reasonable prompt."""
    config = load_archetype("warrior")
    llm_planner = LLMPlanner(
        personality=config["personality"],
        archetype=config["archetype"],
    )

    drives = {"survival": 0.3, "power": 0.7, "wealth": 0.5, "social": 0.1, "exploration": 0.4}
    prompt = llm_planner._build_prompt(drives, "At Britain Bank, healthy.", ["Grow stronger"])

    assert "warrior" in prompt.lower()
    assert "power" in prompt.lower()
    assert "Britain Bank" in prompt

    # Parse goal
    goal = llm_planner._parse_goal('"Hunt skeletons in Despise dungeon"')
    assert goal == "Hunt skeletons in Despise dungeon"

    goal = llm_planner._parse_goal("Goal: Mine ore at the cave")
    assert goal == "Mine ore at the cave"

    # Too short
    assert llm_planner._parse_goal("Hi") is None
    assert llm_planner._parse_goal("") is None

    print("  PASS: llm_planner_prompt")


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: Archetypes + Phase 5 Components")
    print("=" * 60)

    test_all_archetypes_load()
    test_warrior_drives()
    test_crafter_drives()
    test_explorer_drives()
    test_socializer_drives()
    test_combat_personality_differences()
    test_goal_drive_mapping()
    test_crafting_controller()
    test_trading_controller()
    test_llm_planner_prompt()

    print("\nAll Archetype + Phase 5 tests passed!")
