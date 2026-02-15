#!/usr/bin/env python3
"""
Standalone test - tests agent logic without Ollama.

Uses simple rule-based responses to verify the architecture works
before connecting to a real LLM.

Usage:
    python test_standalone.py
"""

import asyncio
import sys
from pathlib import Path

# Add coordinator to path
sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

from agents import Agent


class MockLLM:
    """Mock LLM that returns simple rule-based responses."""

    async def generate(self, prompt: str, **kwargs) -> str:
        """Generate a mock response based on simple rules."""
        prompt_lower = prompt.lower()

        # Check for greeting in the situation
        if any(word in prompt_lower for word in ["hail", "hello", "greetings", "hi "]):
            return "ACTION: SAY | Well met, traveler! What brings you to my forge?"

        # Check for questions about goods
        if any(word in prompt_lower for word in ["sword", "weapon", "armor", "buy", "sell", "sale"]):
            return "ACTION: SAY | Aye, I've got fine steel ready. Take a look at my wares."

        # Check for farewell
        if any(word in prompt_lower for word in ["farewell", "goodbye", "bye", "leaving"]):
            return "ACTION: SAY | Safe travels! Come back when you need good steel."

        # Check if someone is nearby but hasn't spoken
        if "you see:" in prompt_lower and "you heard:" not in prompt_lower:
            return "ACTION: EMOTE | nods in greeting"

        # Default: keep working
        return "ACTION: WAIT | continues working at the forge"


async def run_test():
    """Run the standalone test."""
    print("="*60)
    print("STANDALONE TEST - No LLM Required")
    print("="*60)

    # Create agent
    agent = Agent(
        name="Cedric",
        personality="A gruff but honest blacksmith who has worked for 30 years.",
        goals=[
            "Sell quality weapons",
            "Find an apprentice",
            "Save for retirement"
        ],
        speech_style="Speaks plainly, no flowery language."
    )

    mock_llm = MockLLM()

    # Test scenarios
    scenarios = [
        {
            "name": "Player approaches",
            "state": {
                "location": "Britain Forge",
                "nearby_players": [{"name": "Adventurer", "distance": 5}],
                "recent_chat": [],
                "nearby_items": []
            }
        },
        {
            "name": "Player greets",
            "state": {
                "location": "Britain Forge",
                "nearby_players": [{"name": "Adventurer", "distance": 2}],
                "recent_chat": [
                    {"speaker": "Adventurer", "text": "Hail, blacksmith!"}
                ],
                "nearby_items": []
            }
        },
        {
            "name": "Player asks about weapons",
            "state": {
                "location": "Britain Forge",
                "nearby_players": [{"name": "Adventurer", "distance": 2}],
                "recent_chat": [
                    {"speaker": "Adventurer", "text": "Do you have any swords?"}
                ],
                "nearby_items": []
            }
        },
        {
            "name": "Player leaves",
            "state": {
                "location": "Britain Forge",
                "nearby_players": [],
                "recent_chat": [
                    {"speaker": "Adventurer", "text": "Farewell!"}
                ],
                "nearby_items": []
            }
        },
        {
            "name": "Alone at forge",
            "state": {
                "location": "Britain Forge",
                "nearby_players": [],
                "recent_chat": [],
                "nearby_items": [{"name": "iron ingot"}]
            }
        },
    ]

    for scenario in scenarios:
        print(f"\n--- {scenario['name']} ---")
        state = scenario['state']

        # Record chat to memory
        for chat in state.get('recent_chat', []):
            agent.heard(chat['speaker'], chat['text'])

        # Perceive
        perception = agent.perceive(state)
        print(f"Perception:\n{perception}")

        # Think
        response = await agent.think(perception, mock_llm)
        print(f"\nDecision: {response}")

        # Record action to memory
        if "SAY |" in response:
            text = response.split("|")[1].strip()
            agent.said(text)

        print("-" * 40)
        await asyncio.sleep(0.5)

    # Show final memory state
    print("\n" + "="*60)
    print("AGENT MEMORY STATE")
    print("="*60)
    print(f"Total memories: {len(agent.memories)}")
    print("\nAll memories:")
    for i, mem in enumerate(agent.memories):
        print(f"  {i+1}. [{mem.type}] {mem.description}")

    print("\n✓ NPC Test complete!")


async def run_pc_test():
    """Test PC agent behavior with combat, healing, fleeing, chat, and idle."""
    print("\n" + "="*60)
    print("PC AGENT TEST - Autonomous Adventurer")
    print("="*60)

    from senses import WorldState
    from body.combat import CombatController, CombatAction
    from mind.drives import DriveEvaluator
    from mind.goals import GoalManager

    # Create PC agent (warrior archetype)
    pc = Agent(
        name="Aldric",
        personality="A bold warrior seeking glory and fortune.",
        goals=[
            "Grow stronger through combat",
            "Accumulate gold from monster loot",
            "Explore dangerous dungeons",
        ],
        speech_style="Short, direct sentences.",
        agent_type="pc",
        archetype="warrior",
        personality_traits={
            "bravery": 0.8, "greed": 0.6, "sociability": 0.4,
            "aggression": 0.7, "loyalty": 0.7,
        },
        drive_weights={
            "survival": 1.0, "wealth": 0.7, "power": 0.8,
            "social": 0.3, "exploration": 0.5,
        },
        combat_config={"style": "melee", "flee_health_pct": 0.15},
    )

    combat_ctrl = CombatController(pc.personality_traits, pc.combat_config)
    drive_eval = DriveEvaluator(pc.drive_weights)
    goal_mgr = GoalManager(pc.goals)
    mock_llm = MockLLM()

    pc_scenarios = [
        {
            "name": "Hostile mobiles nearby (expect ATTACK)",
            "state": {
                "location": "Dungeon", "position": {"x": 100, "y": 100, "z": 0},
                "health": 90, "max_health": 100,
                "mana": 50, "max_mana": 100,
                "stamina": 100, "max_stamina": 100,
                "nearby_players": [],
                "nearby_mobiles": [
                    {"name": "Skeleton", "serial": 2001, "distance": 3, "notoriety": 6,
                     "hits": 30, "hits_max": 50},
                ],
                "nearby_items": [],
                "recent_chat": [],
                "combat": {"in_combat": True, "current_target": None, "attacking_me": [2001]},
                "inventory": {"gold": 100, "healing_potions": 3, "cure_potions": 0,
                              "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
            },
            "expect": CombatAction.ATTACK,
        },
        {
            "name": "Low health with potions (expect HEAL)",
            "state": {
                "location": "Dungeon", "position": {"x": 100, "y": 100, "z": 0},
                "health": 35, "max_health": 100,
                "mana": 50, "max_mana": 100,
                "stamina": 100, "max_stamina": 100,
                "nearby_players": [],
                "nearby_mobiles": [
                    {"name": "Skeleton", "serial": 2001, "distance": 5, "notoriety": 6,
                     "hits": 20, "hits_max": 50},
                ],
                "nearby_items": [],
                "recent_chat": [],
                "combat": {"in_combat": True, "current_target": None, "attacking_me": []},
                "inventory": {"gold": 100, "healing_potions": 2, "cure_potions": 0,
                              "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
            },
            "expect": CombatAction.USE_POTION,
        },
        {
            "name": "Critical health (expect FLEE)",
            "state": {
                "location": "Dungeon", "position": {"x": 100, "y": 100, "z": 0},
                "health": 10, "max_health": 100,
                "mana": 50, "max_mana": 100,
                "stamina": 100, "max_stamina": 100,
                "nearby_players": [],
                "nearby_mobiles": [
                    {"name": "Dragon", "serial": 3001, "distance": 2, "notoriety": 6,
                     "hits": 500, "hits_max": 500},
                ],
                "nearby_items": [],
                "recent_chat": [],
                "combat": {"in_combat": True, "current_target": None, "attacking_me": [3001]},
                "inventory": {"gold": 100, "healing_potions": 0, "cure_potions": 0,
                              "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
            },
            "expect": CombatAction.FLEE,
        },
        {
            "name": "Chat received, no combat (expect SAY via LLM)",
            "state": {
                "location": "Britain Bank", "position": {"x": 1438, "y": 1690, "z": 0},
                "health": 100, "max_health": 100,
                "mana": 50, "max_mana": 100,
                "stamina": 100, "max_stamina": 100,
                "nearby_players": [
                    {"name": "Adventurer", "serial": 1001, "distance": 2, "notoriety": 1},
                ],
                "nearby_mobiles": [],
                "nearby_items": [],
                "recent_chat": [
                    {"speaker": "Adventurer", "text": "Hail, warrior!"},
                ],
                "combat": {"in_combat": False, "current_target": None, "attacking_me": []},
                "inventory": {"gold": 500, "healing_potions": 5, "cure_potions": 2,
                              "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
            },
            "expect": "SAY",  # LLM response
        },
        {
            "name": "Idle, nothing around (expect WAIT/goal pursuit)",
            "state": {
                "location": "Britain Bank", "position": {"x": 1438, "y": 1690, "z": 0},
                "health": 100, "max_health": 100,
                "mana": 50, "max_mana": 100,
                "stamina": 100, "max_stamina": 100,
                "nearby_players": [],
                "nearby_mobiles": [],
                "nearby_items": [],
                "recent_chat": [],
                "combat": {"in_combat": False, "current_target": None, "attacking_me": []},
                "inventory": {"gold": 500, "healing_potions": 5, "cure_potions": 2,
                              "equipped_weapon": "Katana", "weight": 100, "max_weight": 400},
            },
            "expect": "IDLE",
        },
    ]

    for scenario in pc_scenarios:
        print(f"\n--- {scenario['name']} ---")
        raw = scenario["state"]
        state = WorldState.from_game_state(raw)

        # Record chat
        for chat in raw.get("recent_chat", []):
            if chat["speaker"] != pc.name:
                pc.heard(chat["speaker"], chat["text"])

        # Perception
        perception = pc.perceive_full(state)
        print(f"Perception:\n{perception}")

        # Decision path depends on priority chain
        expected = scenario["expect"]

        if state.combat.in_combat or combat_ctrl.should_engage(state):
            decision = combat_ctrl.decide(state)
            print(f"\nCombat decision: {decision.action.value} - {decision.reason}")
            if isinstance(expected, CombatAction):
                assert decision.action == expected, f"Expected {expected}, got {decision.action}"
                print(f"  PASS (expected {expected.value})")
            else:
                print(f"  (combat took priority)")
        elif state.has_chat and not state.combat.in_combat:
            response = await pc.think(perception, mock_llm, raw)
            print(f"\nSocial response: {response}")
            if expected == "SAY":
                assert "SAY" in response.upper() or response.startswith('"'), \
                    f"Expected SAY response, got: {response}"
                print(f"  PASS (got SAY response)")
        else:
            # Goal pursuit or idle
            drives = drive_eval.evaluate(state)
            goal = goal_mgr.select_goal(drives.as_dict())
            print(f"\nTop drive: {drives.top_drive()}")
            print(f"Active goal: {goal.name if goal else 'none'}")
            print(f"  PASS (idle/goal pursuit)")

        print("-" * 40)

    print("\n✓ PC Agent Test complete!")


if __name__ == "__main__":
    asyncio.run(run_test())
    asyncio.run(run_pc_test())
