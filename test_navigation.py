#!/usr/bin/env python3
"""
Test Navigator, LootController, and Planner.

Usage:
    python test_navigation.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from senses import WorldState
from body.navigation import Navigator
from body.looting import LootController
from mind.planner import Planner, StepType

# Sample locations matching config.yaml
LOCATIONS = {
    "britain_forge": {"name": "Britain Forge", "x": 1416, "y": 1696, "z": 0},
    "britain_bank": {"name": "Britain Bank", "x": 1438, "y": 1690, "z": 0},
    "tavern": {"name": "The Salty Dog Tavern", "x": 1420, "y": 1710, "z": 0},
    "despise_entrance": {"name": "Despise Entrance", "x": 1296, "y": 1082, "z": 0},
    "covetous_entrance": {"name": "Covetous Entrance", "x": 2498, "y": 916, "z": 0},
}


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


# --- Navigator tests ---

def test_navigator_resolve():
    nav = Navigator(LOCATIONS)

    # Exact key match
    coords = nav.resolve_location("britain_bank")
    assert coords == {"x": 1438, "y": 1690, "z": 0}

    # Display name match
    coords = nav.resolve_location("Britain Bank")
    assert coords == {"x": 1438, "y": 1690, "z": 0}

    # Fuzzy match
    coords = nav.resolve_location("despise")
    assert coords is not None
    assert coords["x"] == 1296

    # Unknown
    assert nav.resolve_location("nowhere_land") is None

    print("  PASS: navigator_resolve")


def test_navigator_is_at():
    nav = Navigator(LOCATIONS)

    pos = {"x": 1440, "y": 1692, "z": 0}  # Very close to Britain Bank
    assert nav.is_at("britain_bank", pos)

    pos_far = {"x": 1500, "y": 1500, "z": 0}
    assert not nav.is_at("britain_bank", pos_far)

    print("  PASS: navigator_is_at")


def test_navigator_move_toward():
    nav = Navigator(LOCATIONS)
    pos = {"x": 1438, "y": 1690, "z": 0}

    cmd = nav.move_toward("despise_entrance", pos)
    assert cmd is not None
    assert cmd["type"] == "move"
    assert cmd["x"] == 1296

    # Unknown dest
    assert nav.move_toward("atlantis", pos) is None

    print("  PASS: navigator_move_toward")


def test_navigator_distance():
    nav = Navigator(LOCATIONS)
    pos = {"x": 1438, "y": 1690, "z": 0}

    # Distance to self
    dist = nav.distance_to("britain_bank", pos)
    assert dist is not None
    assert dist <= 5

    # Distance to Despise
    dist = nav.distance_to("despise_entrance", pos)
    assert dist is not None
    assert dist > 500  # It's far away

    print("  PASS: navigator_distance")


def test_navigator_nearest():
    nav = Navigator(LOCATIONS)
    pos = {"x": 1438, "y": 1690, "z": 0}  # At Britain Bank

    result = nav.nearest_location(pos)
    assert result is not None
    name, dist = result
    assert dist < 10  # Very close to bank

    print("  PASS: navigator_nearest")


# --- LootController tests ---

def test_loot_should_loot():
    traits = {"greed": 0.8}
    lc = LootController(traits)

    # Corpse nearby
    state = make_state(nearby_items=[
        {"name": "corpse of skeleton", "serial": 100, "distance": 2, "is_corpse": True},
    ])
    assert lc.should_loot(state)

    # In combat - don't loot
    state = make_state(
        nearby_items=[
            {"name": "corpse of skeleton", "serial": 100, "distance": 2, "is_corpse": True},
        ],
        combat={"in_combat": True, "current_target": None, "attacking_me": []},
    )
    assert not lc.should_loot(state)

    # Nothing nearby
    state = make_state()
    assert not lc.should_loot(state)

    print("  PASS: loot_should_loot")


def test_loot_prioritize_corpses():
    traits = {"greed": 0.5}
    lc = LootController(traits)

    state = make_state(nearby_items=[
        {"name": "gold", "serial": 101, "distance": 2, "is_corpse": False},
        {"name": "corpse of orc", "serial": 100, "distance": 3, "is_corpse": True},
    ])

    lootable = lc.get_lootable(state)
    assert len(lootable) == 2
    # Corpses should come first
    assert lootable[0]["is_corpse"] is True

    print("  PASS: loot_prioritize_corpses")


def test_loot_command():
    traits = {"greed": 0.7}
    lc = LootController(traits)

    state = make_state(nearby_items=[
        {"name": "corpse of skeleton", "serial": 100, "distance": 2, "is_corpse": True},
    ])

    cmd = lc.get_loot_command(state)
    assert cmd is not None
    assert cmd["type"] == "loot"
    assert cmd["serial"] == 100

    print("  PASS: loot_command")


# --- Planner tests ---

def test_planner_grind_loop():
    planner = Planner(home_location="britain_bank")
    plan = planner.plan_grind_loop("despise_entrance")

    assert len(plan.steps) == 5
    assert plan.steps[0].step_type == StepType.TRAVEL
    assert plan.steps[0].target == "despise_entrance"
    assert plan.steps[1].step_type == StepType.FIGHT_AREA
    assert plan.steps[2].step_type == StepType.LOOT_AREA
    assert plan.steps[3].step_type == StepType.TRAVEL
    assert plan.steps[3].target == "britain_bank"
    assert plan.steps[4].step_type == StepType.REST

    print("  PASS: planner_grind_loop")


def test_planner_travel_step():
    """Simulate a travel step that completes when arrived."""
    nav = Navigator(LOCATIONS)
    planner = Planner(home_location="britain_bank")
    plan = planner.plan_travel("britain_forge")
    planner.set_plan(plan)

    # Far from forge
    state = make_state(position={"x": 1500, "y": 1800, "z": 0})
    cmd = planner.get_next_action(state, nav)
    assert cmd is not None
    assert cmd["type"] == "move"
    assert cmd["x"] == 1416  # Forge coordinates

    # Arrived at forge
    state = make_state(position={"x": 1416, "y": 1696, "z": 0})
    cmd = planner.get_next_action(state, nav)
    # Should advance past travel step
    assert plan.is_complete

    print("  PASS: planner_travel_step")


def test_planner_fight_area_step():
    """Fight area step should yield wait while enemies present, advance when clear."""
    nav = Navigator(LOCATIONS)
    planner = Planner(home_location="britain_bank")

    # Manually create a fight-only plan
    from mind.planner import Plan, PlanStep
    plan = Plan(name="Test", steps=[
        PlanStep(step_type=StepType.FIGHT_AREA, target="dungeon", max_ticks=20),
    ])
    planner.set_plan(plan)

    # Enemies present: wait (combat controller handles actual fighting)
    state = make_state(nearby_mobiles=[
        {"name": "Skeleton", "serial": 1, "distance": 5, "notoriety": 6},
    ])
    cmd = planner.get_next_action(state, nav)
    assert cmd is not None
    assert cmd["type"] == "wait"
    assert not plan.is_complete

    # No enemies: advance
    state = make_state()
    cmd = planner.get_next_action(state, nav)
    assert plan.is_complete

    print("  PASS: planner_fight_area_step")


def test_planner_step_expiry():
    """Steps should expire after max_ticks."""
    nav = Navigator(LOCATIONS)
    planner = Planner(home_location="britain_bank")

    from mind.planner import Plan, PlanStep
    plan = Plan(name="Test", steps=[
        PlanStep(step_type=StepType.FIGHT_AREA, target="dungeon", max_ticks=3),
        PlanStep(step_type=StepType.REST, target="bank", max_ticks=5),
    ])
    planner.set_plan(plan)

    # Use low health so the REST step doesn't auto-complete when recursed into
    state = make_state(
        health=50, max_health=100,
        nearby_mobiles=[
            {"name": "Skeleton", "serial": 1, "distance": 5, "notoriety": 6},
        ],
    )

    # Tick 3 times -- should expire the fight step
    for _ in range(3):
        planner.get_next_action(state, nav)

    assert plan.current_step_idx == 1  # Advanced to REST step

    print("  PASS: planner_step_expiry")


def test_full_grind_simulation():
    """Simulate a complete grind loop: travel -> fight -> loot -> travel home -> rest."""
    nav = Navigator(LOCATIONS)
    planner = Planner(home_location="britain_bank")
    plan = planner.plan_grind_loop("despise_entrance")
    planner.set_plan(plan)

    # Step 1: Travel to dungeon (not there yet)
    state = make_state(position={"x": 1438, "y": 1690, "z": 0})
    cmd = planner.get_next_action(state, nav)
    assert cmd["type"] == "move"
    assert plan.current_step_idx == 0

    # Arrive at dungeon
    state = make_state(position={"x": 1296, "y": 1082, "z": 0})
    cmd = planner.get_next_action(state, nav)
    assert plan.current_step_idx == 1  # Advanced to FIGHT_AREA

    # Step 2: Fight area (enemies present)
    state = make_state(
        position={"x": 1296, "y": 1082, "z": 0},
        nearby_mobiles=[
            {"name": "Skeleton", "serial": 1, "distance": 5, "notoriety": 6},
        ],
    )
    cmd = planner.get_next_action(state, nav)
    assert cmd["type"] == "wait"  # Combat controller handles actual fight

    # Enemies cleared
    state = make_state(position={"x": 1296, "y": 1082, "z": 0})
    cmd = planner.get_next_action(state, nav)
    assert plan.current_step_idx == 2  # Advanced to LOOT_AREA

    # Step 3: Loot area (corpse present)
    state = make_state(
        position={"x": 1296, "y": 1082, "z": 0},
        nearby_items=[
            {"name": "corpse of skeleton", "serial": 100, "distance": 2, "is_corpse": True},
        ],
    )
    cmd = planner.get_next_action(state, nav)
    assert cmd["type"] == "loot"

    # Corpses gone
    state = make_state(position={"x": 1296, "y": 1082, "z": 0})
    cmd = planner.get_next_action(state, nav)
    assert plan.current_step_idx == 3  # Advanced to TRAVEL home

    # Step 4: Travel home
    cmd = planner.get_next_action(state, nav)
    assert cmd["type"] == "move"

    # Arrive home
    state = make_state(position={"x": 1438, "y": 1690, "z": 0}, health=70, max_health=100)
    cmd = planner.get_next_action(state, nav)
    assert plan.current_step_idx == 4  # Advanced to REST

    # Step 5: Rest (health not full)
    cmd = planner.get_next_action(state, nav)
    assert cmd["type"] == "wait"

    # Fully healed
    state = make_state(position={"x": 1438, "y": 1690, "z": 0})
    cmd = planner.get_next_action(state, nav)
    assert plan.is_complete

    print("  PASS: full_grind_simulation")


if __name__ == "__main__":
    print("=" * 60)
    print("TEST: Navigation + Looting + Planner")
    print("=" * 60)

    test_navigator_resolve()
    test_navigator_is_at()
    test_navigator_move_toward()
    test_navigator_distance()
    test_navigator_nearest()
    test_loot_should_loot()
    test_loot_prioritize_corpses()
    test_loot_command()
    test_planner_grind_loop()
    test_planner_travel_step()
    test_planner_fight_area_step()
    test_planner_step_expiry()
    test_full_grind_simulation()

    print("\nAll Navigation + Looting + Planner tests passed!")
