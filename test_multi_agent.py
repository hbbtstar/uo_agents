#!/usr/bin/env python3
"""
Multi-Agent Test - Test all agents with the same scenarios.

Shows how different personalities respond to the same situations.
"""

import asyncio
import sys
from pathlib import Path

# Add coordinator to path
sys.path.insert(0, str(Path(__file__).parent / "coordinator"))

import yaml
from agents import Agent
from llm import OllamaClient
from actions import ActionExecutor


async def test_agent(agent: Agent, llm: OllamaClient, scenario: dict) -> str:
    """Run a single scenario with an agent."""
    game_state = scenario["state"]

    # Record any chat to memory
    for chat in game_state.get("recent_chat", []):
        agent.heard(chat["speaker"], chat["text"])

    # Get perception and decision
    perception = agent.perceive(game_state)
    decision = await agent.think(perception, llm, game_state)

    return decision


async def main():
    # Load config
    config_path = Path(__file__).parent / "config.yaml"
    with open(config_path) as f:
        config = yaml.safe_load(f)

    # Initialize LLM
    llm = OllamaClient(
        base_url=config["llm"]["base_url"],
        fast_model=config["llm"]["fast_model"],
        smart_model=config["llm"]["smart_model"],
        timeout=30.0
    )

    # Check Ollama
    if not await llm.check_availability():
        print("ERROR: Ollama not available!")
        return

    # Create all agents
    agents = {}
    for agent_config in config.get("agents", []):
        agent = Agent(
            name=agent_config["name"],
            personality=agent_config.get("personality", ""),
            goals=agent_config.get("goals", []),
            speech_style=agent_config.get("speech_style", ""),
            knowledge=agent_config.get("knowledge", []),
            home_location=agent_config.get("home_location", ""),
            relationships=agent_config.get("relationships", {}),
        )
        agents[agent.name] = agent

    print("=" * 70)
    print(f"MULTI-AGENT TEST - {len(agents)} agents loaded")
    print("=" * 70)
    print(f"Agents: {', '.join(agents.keys())}")
    print()

    # Test scenarios
    scenarios = [
        {
            "name": "Greeting",
            "prompt": "Hail, friend! Well met!",
            "state": {
                "location": "Britain",
                "nearby_players": [{"name": "Traveler", "distance": 2}],
                "recent_chat": [{"speaker": "Traveler", "text": "Hail, friend! Well met!"}],
            }
        },
        {
            "name": "Question about rumors",
            "prompt": "Have you heard any interesting rumors lately?",
            "state": {
                "location": "Britain",
                "nearby_players": [{"name": "Traveler", "distance": 2}],
                "recent_chat": [{"speaker": "Traveler", "text": "Have you heard any interesting rumors lately?"}],
            }
        },
        {
            "name": "Asking for help",
            "prompt": "I'm new to Britain. Can you help me?",
            "state": {
                "location": "Britain",
                "nearby_players": [{"name": "Traveler", "distance": 2}],
                "recent_chat": [{"speaker": "Traveler", "text": "I'm new to Britain. Can you help me?"}],
            }
        },
    ]

    # Run each scenario with each agent
    for scenario in scenarios:
        print("=" * 70)
        print(f"SCENARIO: {scenario['name']}")
        print(f"Traveler says: \"{scenario['prompt']}\"")
        print("=" * 70)
        print()

        for name, agent in agents.items():
            # Create fresh agent state for each scenario
            agent.memories = []

            response = await test_agent(agent, llm, scenario)

            # Clean up response for display
            response = response.strip()
            if len(response) > 200:
                response = response[:200] + "..."

            print(f"  {name:12} ({agent.home_location}):")
            print(f"    \"{response}\"")
            print()

        print("-" * 70)
        print()
        await asyncio.sleep(0.5)  # Brief pause between scenarios

    print("=" * 70)
    print("TEST COMPLETE")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
