#!/usr/bin/env python3
"""
UO Agent Coordinator - Main entry point.

This is the brain that coordinates all agents. It:
1. Loads agent configurations
2. Starts a TCP server for ClassicAssist bridges
3. Processes game state updates from bridges
4. Runs agent perception -> thinking -> action loop
5. Sends commands back to bridges

Usage:
    python main.py              # Run with default config
    python main.py --config path/to/config.yaml
    python main.py --test       # Run in test mode (no game connection)
"""

import asyncio
import json
import logging
import argparse
from pathlib import Path
from typing import Dict, Any, Optional

import yaml

from agents import Agent
from actions import ActionExecutor, TypeSafeParser
from llm import OllamaClient
from senses import WorldState
from body.combat import CombatController
from body.navigation import Navigator
from body.looting import LootController
from body.crafting import CraftingController
from body.trading import TradingController
from mind.drives import DriveEvaluator
from mind.goals import GoalManager
from mind.planner import Planner
from mind.llm_planner import LLMPlanner
from mind.npc_gate import NpcGate

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s | %(levelname)-7s | %(name)s | %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger("coordinator")


class AgentCoordinator:
    """
    Main coordinator that manages agents and their connections to the game.
    """

    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.agents: Dict[str, Agent] = {}
        self.llm: Optional[OllamaClient] = None
        self.executor: Optional[ActionExecutor] = None

        # Server state
        self.server: Optional[asyncio.Server] = None
        self.running = False

        # Track connected bridges
        self.connections: Dict[str, asyncio.StreamWriter] = {}

        # PC agent components (keyed by agent name)
        self.combat_controllers: Dict[str, CombatController] = {}
        self.drive_evaluators: Dict[str, DriveEvaluator] = {}
        self.goal_managers: Dict[str, GoalManager] = {}
        self.navigators: Dict[str, Navigator] = {}
        self.loot_controllers: Dict[str, LootController] = {}
        self.planners: Dict[str, Planner] = {}
        self.crafting_controllers: Dict[str, CraftingController] = {}
        self.trading_controllers: Dict[str, TradingController] = {}
        self.llm_planners: Dict[str, LLMPlanner] = {}
        self.npc_gates: Dict[str, NpcGate] = {}

    async def initialize(self):
        """Initialize all components."""
        logger.info("Initializing coordinator...")

        # Initialize LLM client
        llm_config = self.config.get("llm", {})
        self.llm = OllamaClient(
            base_url=llm_config.get("base_url", "http://localhost:11434"),
            fast_model=llm_config.get("fast_model", "qwen2.5:0.5b-instruct"),
            smart_model=llm_config.get("smart_model", "qwen2.5:1.5b-instruct"),
            timeout=llm_config.get("timeout", 20.0),
            prompt_mode=llm_config.get("prompt_mode", "ollama"),
            max_concurrent=llm_config.get("max_concurrent", 2),
        )

        # Check Ollama availability
        if not await self.llm.check_availability():
            logger.error("Ollama not available! Make sure it's running: ollama serve")
            logger.error(f"Then pull models: ollama pull {self.llm.fast_model}")
            # Continue anyway for testing

        # Initialize action executor with locations
        locations = self.config.get("locations", {})

        # Optional TypeSafe parsing for ambiguous model output. Off by
        # default so the stack stays fully local; see config.yaml.
        typesafe_config = self.config.get("typesafe", {})
        typesafe_parser = None
        if typesafe_config.get("enabled", False):
            typesafe_parser = TypeSafeParser(
                locations,
                model=typesafe_config.get("model"),
                timeout=typesafe_config.get("timeout", 5.0),
                min_confidence=typesafe_config.get("min_confidence", 0.0),
            )
            logger.info("TypeSafe action parsing requested (enabled in config)")

        self.executor = ActionExecutor(locations, typesafe_parser=typesafe_parser)

        # Create agents from config
        for agent_config in self.config.get("agents", []):
            agent = self._create_agent(agent_config)
            self.agents[agent.name] = agent
            logger.info(f"Created agent: {agent.name} (type={agent.agent_type})")

        # Load PC archetypes from config/archetypes/
        self._load_archetypes()

        # Two-step decisions pick MOVE targets from the executor's location set.
        for agent in self.agents.values():
            agent.known_locations = list(locations.keys())

        logger.info(f"Initialized {len(self.agents)} agents")

    def _create_agent(self, agent_config: Dict[str, Any]) -> Agent:
        """Create an Agent from a config dict (works for both NPC and PC)."""
        # Merge top-level skills into combat config for convenience
        combat_config = dict(agent_config.get("combat", {}))
        if "skills" in agent_config:
            combat_config["skills"] = agent_config["skills"]

        agent = Agent(
            name=agent_config["name"],
            personality=agent_config.get("personality", ""),
            goals=agent_config.get("goals", []),
            speech_style=agent_config.get("speech_style", ""),
            knowledge=agent_config.get("knowledge", []),
            home_location=agent_config.get("home_location", ""),
            relationships=agent_config.get("relationships", {}),
            agent_type=agent_config.get("agent_type", "npc"),
            archetype=agent_config.get("archetype", ""),
            personality_traits=agent_config.get("personality_traits", {}),
            drive_weights=agent_config.get("drive_weights", {}),
            combat_config=combat_config,
        )

        if agent.is_pc:
            self._init_pc_components(agent)

        return agent

    def _load_archetypes(self):
        """Load PC agents from config/archetypes/*.yaml files."""
        # Try paths relative to config file or script
        archetype_dirs = [
            Path(__file__).parent.parent / "config" / "archetypes",
            Path("config") / "archetypes",
        ]

        for archetype_dir in archetype_dirs:
            if not archetype_dir.exists():
                continue

            for yaml_file in sorted(archetype_dir.glob("*.yaml")):
                try:
                    with open(yaml_file) as f:
                        archetype_config = yaml.safe_load(f)

                    name = archetype_config.get("name")
                    if not name:
                        continue

                    # Skip if already loaded from main config
                    if name in self.agents:
                        logger.debug(f"Skipping archetype {name} (already in config)")
                        continue

                    agent = self._create_agent(archetype_config)
                    self.agents[agent.name] = agent
                    logger.info(f"Loaded archetype: {agent.name} ({yaml_file.stem})")
                except Exception as e:
                    logger.error(f"Error loading archetype {yaml_file}: {e}")

            break  # Only use first valid directory

    def _init_pc_components(self, agent: Agent):
        """Initialize PC-specific components for an agent."""
        name = agent.name
        locations = self.config.get("locations", {})

        self.combat_controllers[name] = CombatController(
            personality_traits=agent.personality_traits,
            combat_config=agent.combat_config,
        )

        self.drive_evaluators[name] = DriveEvaluator(
            drive_weights=agent.drive_weights,
        )

        self.goal_managers[name] = GoalManager(
            goal_texts=agent.goals,
        )

        self.navigators[name] = Navigator(locations)

        self.loot_controllers[name] = LootController(
            personality_traits=agent.personality_traits,
        )

        self.planners[name] = Planner(
            home_location=agent.home_location or "britain_bank",
        )

        self.crafting_controllers[name] = CraftingController(
            skills=agent.combat_config.get("skills", []),
            personality_traits=agent.personality_traits,
        )

        self.trading_controllers[name] = TradingController(
            personality_traits=agent.personality_traits,
        )

        self.llm_planners[name] = LLMPlanner(
            personality=agent.personality,
            speech_style=agent.speech_style,
            archetype=agent.archetype,
            interval=60.0,
        )

        logger.info(f"Initialized PC components for {name}: "
                     f"flee@{self.combat_controllers[name].flee_health_pct:.0%}, "
                     f"drives={list(agent.drive_weights.keys())}")

    async def shutdown(self):
        """Release resources held by optional components."""
        parser = getattr(self.executor, "typesafe_parser", None) if self.executor else None
        if parser:
            await parser.aclose()

    async def start_server(self):
        """Start the TCP server for ClassicAssist bridges."""
        coord_config = self.config.get("coordinator", {})
        host = coord_config.get("host", "127.0.0.1")
        port = coord_config.get("port", 9999)

        self.server = await asyncio.start_server(
            self._handle_connection,
            host,
            port
        )

        self.running = True
        logger.info(f"Coordinator server listening on {host}:{port}")

        async with self.server:
            await self.server.serve_forever()

    async def _handle_connection(
        self,
        reader: asyncio.StreamReader,
        writer: asyncio.StreamWriter
    ):
        """Handle a connection from a ClassicAssist bridge."""
        addr = writer.get_extra_info('peername')
        logger.info(f"Bridge connected from {addr}")

        try:
            while self.running:
                # Read message from bridge
                data = await asyncio.wait_for(reader.read(8192), timeout=30.0)
                if not data:
                    break

                # Parse JSON message
                try:
                    msg = json.loads(data.decode())
                except json.JSONDecodeError as e:
                    logger.warning(f"Invalid JSON from bridge: {e}")
                    continue

                # Process the message
                response = await self._process_message(msg)

                # Send response
                writer.write(json.dumps(response).encode())
                await writer.drain()

        except asyncio.TimeoutError:
            logger.info(f"Bridge {addr} timed out")
        except ConnectionResetError:
            logger.info(f"Bridge {addr} disconnected")
        except Exception as e:
            logger.error(f"Error handling bridge {addr}: {e}")
        finally:
            writer.close()
            await writer.wait_closed()
            logger.info(f"Bridge {addr} closed")

    async def _process_message(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """
        Process a message from a bridge and return a response.

        Message types:
        - "tick": Regular game state update
        - "register": Bridge registering for an agent
        - "event": Specific game event (combat, trade, etc)
        """
        msg_type = msg.get("type", "unknown")

        if msg_type == "tick":
            return await self._handle_tick(msg)

        elif msg_type == "register":
            return self._handle_register(msg)

        elif msg_type == "event":
            return await self._handle_event(msg)

        else:
            logger.warning(f"Unknown message type: {msg_type}")
            return {"status": "error", "message": f"Unknown type: {msg_type}"}

    async def _handle_tick(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """
        Handle a tick (regular game state update).

        Branches: NPCs use perceive->think->act. PCs use priority-based _handle_pc_tick.
        """
        agent_name = msg.get("agent_name", list(self.agents.keys())[0] if self.agents else None)

        if not agent_name or agent_name not in self.agents:
            return {"status": "error", "message": f"Unknown agent: {agent_name}"}

        agent = self.agents[agent_name]
        game_state = msg.get("state", {})

        # Update agent's location
        agent.current_location = game_state.get("location", "")

        # Process any chat messages into agent memory
        for chat in game_state.get("recent_chat", []):
            speaker = chat.get("speaker", "Someone")
            text = chat.get("text", "")
            if speaker != agent.name:  # Don't record our own speech
                agent.heard(speaker, text)

        # Branch on agent type
        if agent.is_pc:
            return await self._handle_pc_tick(agent, game_state)
        else:
            return await self._handle_npc_tick(agent, game_state)

    async def _handle_npc_tick(self, agent: Agent, game_state: Dict[str, Any]) -> Dict[str, Any]:
        """Handle NPC tick - gate, then perceive->think->act."""
        # === GATE (rule-based, no LLM) ===
        # Most ticks nothing has changed and the answer is WAIT. Do not
        # spend ~2.5s of prefill to have the model say so.
        gate = self.npc_gates.get(agent.name)
        if gate is None:
            npc_config = self.config.get("npc", {})
            gate = NpcGate(
                social_cooldown=npc_config.get("social_cooldown", 20.0),
                idle_interval=npc_config.get("idle_interval", 60.0),
                social_distance=npc_config.get("social_distance", 5),
            )
            self.npc_gates[agent.name] = gate

        think, reason = gate.should_think(game_state)
        if not think:
            logger.debug(f"{agent.name} [IDLE] {reason}")
            return {"status": "ok", "command": {"type": "wait", "duration": 1000}}
        gate.mark_thought()
        logger.info(f"{agent.name} [THINK] {reason}")

        # === PERCEPTION ===
        perception = agent.perceive(game_state)
        logger.debug(f"{agent.name} perceives:\n{perception}")

        # === THINKING ===
        decision = await agent.think(perception, self.llm, game_state)
        logger.info(f"{agent.name} decides: {decision}")

        # === ACTION ===
        action_type, details = await self.executor.parse_async(decision, context=perception)
        command = self.executor.to_command(action_type, details)

        # Record what we did
        if action_type == "SAY":
            agent.said(details)
        elif action_type != "WAIT":
            agent.did(f"{action_type.lower()}: {details}")

        # Build response
        response = {"status": "ok"}
        if command:
            response["command"] = command

        return response

    async def _handle_pc_tick(self, agent: Agent, game_state: Dict[str, Any]) -> Dict[str, Any]:
        """
        Handle PC agent tick with priority chain:
        combat > loot > social > crafting > trading > goal pursuit (planner) > LLM re-eval > idle
        """
        name = agent.name
        state = WorldState.from_game_state(game_state)

        combat_ctrl = self.combat_controllers.get(name)
        drive_eval = self.drive_evaluators.get(name)
        goal_mgr = self.goal_managers.get(name)
        navigator = self.navigators.get(name)
        loot_ctrl = self.loot_controllers.get(name)
        planner = self.planners.get(name)
        craft_ctrl = self.crafting_controllers.get(name)
        trade_ctrl = self.trading_controllers.get(name)
        llm_planner = self.llm_planners.get(name)

        # Rich perception for logging/memory
        perception = agent.perceive_full(state)
        logger.debug(f"{name} perceives:\n{perception}")

        # --- Priority 1: COMBAT (rule-based, no LLM) ---
        if combat_ctrl and (state.combat.in_combat or combat_ctrl.should_engage(state)):
            decision = combat_ctrl.decide(state)
            command = decision.to_command()
            logger.info(f"{name} [COMBAT] {decision.reason}")
            agent.did(f"combat: {decision.reason}")

            response = {"status": "ok"}
            if command:
                response["command"] = command
            return response

        # --- Priority 2: LOOT (check for nearby corpses/items) ---
        if loot_ctrl and loot_ctrl.should_loot(state):
            command = loot_ctrl.get_loot_command(state)
            if command:
                logger.info(f"{name} [LOOT] Looting {command.get('target')}")
                agent.did(f"loot: {command.get('target')}")
                return {"status": "ok", "command": command}

        # --- Priority 3: SOCIAL (LLM for chat responses) ---
        if state.has_chat:
            decision = await agent.think(perception, self.llm, game_state)
            logger.info(f"{name} [SOCIAL] {decision}")

            action_type, details = await self.executor.parse_async(decision, context=perception)
            command = self.executor.to_command(action_type, details)

            if action_type == "SAY":
                agent.said(details)
            elif action_type != "WAIT":
                agent.did(f"{action_type.lower()}: {details}")

            response = {"status": "ok"}
            if command:
                response["command"] = command
            return response

        # --- Priority 3.5: CRAFTING (if at a crafting location with skills) ---
        if craft_ctrl and craft_ctrl.active_session:
            command = craft_ctrl.tick(state)
            if command:
                logger.info(f"{name} [CRAFT] {craft_ctrl.active_session.skill}")
                agent.did(f"crafting: {craft_ctrl.active_session.skill}")
                return {"status": "ok", "command": command}

        # --- Priority 3.6: TRADING (buy supplies if needed) ---
        if trade_ctrl and trade_ctrl.should_buy_supplies(state):
            command = trade_ctrl.get_buy_command(state)
            if command:
                logger.info(f"{name} [TRADE] Buying {command.get('item')}")
                agent.did(f"buying: {command.get('item')}")
                return {"status": "ok", "command": command}

        # --- Priority 4: GOAL PURSUIT (via planner + navigator) ---
        if drive_eval and goal_mgr and planner and navigator:
            drives = drive_eval.evaluate(state)
            goal = goal_mgr.select_goal(drives.as_dict())

            # Periodic LLM strategic re-evaluation
            if llm_planner and llm_planner.should_evaluate() and self.llm:
                llm_goal = await llm_planner.generate_goal(
                    self.llm, drives.as_dict(), perception, [g.name for g in goal_mgr.goals]
                )
                if llm_goal:
                    logger.info(f"{name} [LLM_PLAN] New goal from LLM: {llm_goal}")

            # If we have a plan, follow it
            if planner.active_plan and not planner.active_plan.is_complete:
                step = planner.active_plan.current_step
                logger.info(f"{name} [PLAN] {planner.active_plan.name} - "
                           f"step: {step.step_type.value} -> {step.target}")
                command = planner.get_next_action(state, navigator)
                if command:
                    agent.did(f"plan: {step.step_type.value} {step.target}")
                    return {"status": "ok", "command": command}
                return {"status": "ok", "command": {"type": "wait", "duration": 1000}}

            # No active plan -- create one based on top drive and goal
            if goal:
                top = drives.top_drive()
                logger.info(f"{name} [GOAL] {goal.name} (drive: {top})")

                if top == "power":
                    plan = planner.plan_grind_loop("despise_entrance")
                    planner.set_plan(plan)
                    agent.did(f"planned: {plan.name}")
                    return {"status": "ok", "command": {"type": "wait", "duration": 500}}

                elif top == "exploration":
                    dest = self._pick_exploration_dest(navigator, state)
                    plan = planner.plan_travel(dest)
                    planner.set_plan(plan)
                    agent.did(f"planned: {plan.name}")
                    return {"status": "ok", "command": {"type": "wait", "duration": 500}}

                elif top == "survival":
                    plan = planner.plan_rest()
                    planner.set_plan(plan)
                    agent.did(f"planned: {plan.name}")
                    return {"status": "ok", "command": {"type": "wait", "duration": 500}}

                elif top == "wealth":
                    # Crafters craft, others grind
                    if craft_ctrl and craft_ctrl.can_craft(state):
                        skill = craft_ctrl.get_craft_skill(state)
                        craft_ctrl.start_session(skill, state.location)
                        agent.did(f"started crafting: {skill}")
                        return {"status": "ok", "command": {"type": "wait", "duration": 500}}
                    else:
                        plan = planner.plan_grind_loop("covetous_entrance")
                        planner.set_plan(plan)
                        agent.did(f"planned: {plan.name}")
                        return {"status": "ok", "command": {"type": "wait", "duration": 500}}

                elif top == "social":
                    if state.nearby_players:
                        decision = await agent.think(perception, self.llm, game_state)
                        action_type, details = await self.executor.parse_async(
                            decision, context=perception
                        )
                        command = self.executor.to_command(action_type, details)
                        if action_type == "SAY":
                            agent.said(details)
                        response = {"status": "ok"}
                        if command:
                            response["command"] = command
                        return response
                    else:
                        # Travel to tavern to socialize
                        plan = planner.plan_travel("tavern")
                        planner.set_plan(plan)
                        agent.did(f"planned: {plan.name}")
                        return {"status": "ok", "command": {"type": "wait", "duration": 500}}

        # --- Priority 5: IDLE ---
        logger.debug(f"{name} [IDLE] Nothing to do")
        return {"status": "ok", "command": {"type": "wait", "duration": 2000}}

    def _pick_exploration_dest(self, navigator: Navigator, state: WorldState) -> str:
        """Pick an interesting destination for exploration, far from current position."""
        interesting = ["despise_entrance", "destard_entrance", "covetous_entrance",
                       "shame_entrance", "mining_cave"]

        best = interesting[0]
        best_dist = 0
        for loc in interesting:
            dist = navigator.distance_to(loc, state.position)
            if dist is not None and dist > best_dist:
                best_dist = dist
                best = loc

        return best

    def _handle_register(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """Handle bridge registration."""
        agent_name = msg.get("agent_name")

        if agent_name not in self.agents:
            return {
                "status": "error",
                "message": f"Unknown agent: {agent_name}",
                "available_agents": list(self.agents.keys())
            }

        logger.info(f"Bridge registered for agent: {agent_name}")
        return {"status": "ok", "agent": agent_name}

    async def _handle_event(self, msg: Dict[str, Any]) -> Dict[str, Any]:
        """Handle specific game events."""
        event_type = msg.get("event_type")
        agent_name = msg.get("agent_name")

        if agent_name and agent_name in self.agents:
            agent = self.agents[agent_name]

            # Record the event as a memory
            event_desc = msg.get("description", f"Event: {event_type}")
            importance = msg.get("importance", 6)
            agent.observe(event_desc, obs_type="felt", importance=importance)

        return {"status": "ok"}

    def get_status(self) -> Dict[str, Any]:
        """Get coordinator status for monitoring."""
        return {
            "running": self.running,
            "agents": {
                name: agent.get_status()
                for name, agent in self.agents.items()
            }
        }


async def run_test_mode(coordinator: AgentCoordinator):
    """
    Run in test mode - simulate game ticks without actual game connection.
    Useful for testing agent behavior.
    """
    logger.info("Running in TEST MODE (no game connection)")

    # Get first agent
    if not coordinator.agents:
        logger.error("No agents configured!")
        return

    agent_name = list(coordinator.agents.keys())[0]
    agent = coordinator.agents[agent_name]

    # Simulate some game states
    test_scenarios = [
        # Scenario 1: Player approaches
        {
            "location": "Britain Forge",
            "nearby_players": [
                {"name": "Adventurer", "distance": 3}
            ],
            "recent_chat": [],
            "nearby_items": [{"name": "iron ingot"}, {"name": "tongs"}]
        },
        # Scenario 2: Player greets
        {
            "location": "Britain Forge",
            "nearby_players": [
                {"name": "Adventurer", "distance": 2}
            ],
            "recent_chat": [
                {"speaker": "Adventurer", "text": "Hail, blacksmith! Fine day for smithing!"}
            ],
            "nearby_items": []
        },
        # Scenario 3: Player asks about goods
        {
            "location": "Britain Forge",
            "nearby_players": [
                {"name": "Adventurer", "distance": 2}
            ],
            "recent_chat": [
                {"speaker": "Adventurer", "text": "Do you have any swords for sale?"}
            ],
            "nearby_items": []
        },
        # Scenario 4: Player leaves
        {
            "location": "Britain Forge",
            "nearby_players": [],
            "recent_chat": [
                {"speaker": "Adventurer", "text": "Farewell, Cedric!"}
            ],
            "nearby_items": []
        },
    ]

    print("\n" + "="*60)
    print("TEST MODE - Simulating game interactions")
    print("="*60 + "\n")

    for i, state in enumerate(test_scenarios):
        print(f"\n--- Scenario {i+1} ---")
        print(f"Location: {state['location']}")
        if state['nearby_players']:
            print(f"Nearby: {[p['name'] for p in state['nearby_players']]}")
        if state['recent_chat']:
            for chat in state['recent_chat']:
                print(f"Chat: {chat['speaker']}: \"{chat['text']}\"")

        # Process through agent
        msg = {
            "type": "tick",
            "agent_name": agent_name,
            "state": state
        }

        response = await coordinator._process_message(msg)

        print(f"\n{agent_name}'s response:")
        if "command" in response:
            cmd = response["command"]
            if cmd["type"] == "say":
                print(f'  SAYS: "{cmd["text"]}"')
            elif cmd["type"] == "emote":
                print(f'  EMOTES: *{cmd["text"]}*')
            elif cmd["type"] == "move":
                print(f'  MOVES TO: ({cmd["x"]}, {cmd["y"]})')
            elif cmd["type"] == "wait":
                print(f'  WAITS (thinking...)')
        else:
            print("  (no action)")

        print("-" * 40)

        # Small delay between scenarios
        await asyncio.sleep(1)

    print("\n" + "="*60)
    print("TEST COMPLETE")
    print("="*60)

    # Show agent status
    print(f"\nAgent memories: {len(agent.memories)}")
    print("Recent memories:")
    for mem in agent.memories[-5:]:
        print(f"  - {mem}")


async def main():
    parser = argparse.ArgumentParser(description="UO Agent Coordinator")
    parser.add_argument(
        "--config",
        type=str,
        default="config.yaml",
        help="Path to config file"
    )
    parser.add_argument(
        "--test",
        action="store_true",
        help="Run in test mode (no game connection)"
    )
    args = parser.parse_args()

    # Load config
    config_path = Path(args.config)
    if not config_path.exists():
        # Try relative to script
        config_path = Path(__file__).parent.parent / "config.yaml"

    if not config_path.exists():
        logger.error(f"Config file not found: {args.config}")
        return

    with open(config_path) as f:
        config = yaml.safe_load(f)

    # Create and initialize coordinator
    coordinator = AgentCoordinator(config)
    await coordinator.initialize()

    try:
        if args.test:
            # Run test mode
            await run_test_mode(coordinator)
        else:
            # Start server and wait
            await coordinator.start_server()
    finally:
        await coordinator.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
