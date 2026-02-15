"""
Planner - rule-based plans for common activity patterns.

Generates sequences of steps (PlanSteps) for goals like "grind monsters",
"travel to location", "sell loot". Each step maps to a concrete action
via get_next_action().
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict, Any

from senses.world_state import WorldState


class StepType(Enum):
    TRAVEL = "travel"         # Move to a location
    FIGHT_AREA = "fight_area"  # Fight monsters in current area
    LOOT_AREA = "loot_area"   # Loot corpses/items in current area
    REST = "rest"             # Wait and heal
    SELL = "sell"             # Sell items at vendor
    IDLE = "idle"             # Do nothing


@dataclass
class PlanStep:
    """A single step in a plan."""
    step_type: StepType
    target: str = ""          # Location name or target description
    duration: int = 0         # How many ticks to spend on this step (0 = until condition met)
    ticks_spent: int = 0      # How many ticks we've been on this step
    max_ticks: int = 30       # Safety limit to avoid getting stuck

    @property
    def is_expired(self) -> bool:
        return self.ticks_spent >= self.max_ticks


@dataclass
class Plan:
    """A sequence of steps to accomplish a goal."""
    name: str
    steps: List[PlanStep] = field(default_factory=list)
    current_step_idx: int = 0

    @property
    def current_step(self) -> Optional[PlanStep]:
        if 0 <= self.current_step_idx < len(self.steps):
            return self.steps[self.current_step_idx]
        return None

    @property
    def is_complete(self) -> bool:
        return self.current_step_idx >= len(self.steps)

    def advance(self):
        """Move to the next step."""
        self.current_step_idx += 1


class Planner:
    """
    Rule-based planner that creates Plans for common goal patterns.

    Plans are simple linear sequences. The planner doesn't do replanning;
    if a step fails or expires, it advances to the next one.
    """

    def __init__(self, home_location: str = "britain_bank"):
        self.home_location = home_location
        self.active_plan: Optional[Plan] = None

    def plan_grind_loop(self, target_location: str) -> Plan:
        """
        Create a plan for: travel to dungeon -> fight -> loot -> travel back.
        """
        return Plan(
            name=f"Grind at {target_location}",
            steps=[
                PlanStep(step_type=StepType.TRAVEL, target=target_location, max_ticks=60),
                PlanStep(step_type=StepType.FIGHT_AREA, target=target_location, max_ticks=40),
                PlanStep(step_type=StepType.LOOT_AREA, target=target_location, max_ticks=10),
                PlanStep(step_type=StepType.TRAVEL, target=self.home_location, max_ticks=60),
                PlanStep(step_type=StepType.REST, target=self.home_location, max_ticks=5),
            ],
        )

    def plan_travel(self, destination: str) -> Plan:
        """Create a simple travel plan."""
        return Plan(
            name=f"Travel to {destination}",
            steps=[
                PlanStep(step_type=StepType.TRAVEL, target=destination, max_ticks=60),
            ],
        )

    def plan_rest(self) -> Plan:
        """Travel home and rest."""
        return Plan(
            name="Rest at home",
            steps=[
                PlanStep(step_type=StepType.TRAVEL, target=self.home_location, max_ticks=60),
                PlanStep(step_type=StepType.REST, target=self.home_location, max_ticks=10),
            ],
        )

    def get_active_plan(self) -> Optional[Plan]:
        return self.active_plan

    def set_plan(self, plan: Plan):
        self.active_plan = plan

    def clear_plan(self):
        self.active_plan = None

    def get_next_action(self, state: WorldState, navigator) -> Optional[Dict[str, Any]]:
        """
        Get the next action for the current plan step.

        Returns a command dict or None if no plan/step is active.
        """
        if not self.active_plan or self.active_plan.is_complete:
            return None

        step = self.active_plan.current_step
        if not step:
            return None

        step.ticks_spent += 1

        # Check if step has expired
        if step.is_expired:
            self.active_plan.advance()
            return self.get_next_action(state, navigator)

        if step.step_type == StepType.TRAVEL:
            return self._handle_travel(step, state, navigator)
        elif step.step_type == StepType.FIGHT_AREA:
            return self._handle_fight_area(step, state)
        elif step.step_type == StepType.LOOT_AREA:
            return self._handle_loot_area(step, state)
        elif step.step_type == StepType.REST:
            return self._handle_rest(step, state)
        elif step.step_type == StepType.SELL:
            # Phase 5
            self.active_plan.advance()
            return None
        else:
            return None

    def _handle_travel(self, step: PlanStep, state: WorldState, navigator) -> Optional[Dict[str, Any]]:
        """Handle a travel step. Advance when arrived."""
        if navigator.is_at(step.target, state.position):
            self.active_plan.advance()
            return {"type": "wait", "duration": 500}

        cmd = navigator.move_toward(step.target, state.position)
        return cmd

    def _handle_fight_area(self, step: PlanStep, state: WorldState) -> Optional[Dict[str, Any]]:
        """Handle fight_area step. Advance when no more enemies or time's up."""
        if not state.enemies_nearby:
            # No enemies left, done fighting
            self.active_plan.advance()
            return None

        # The combat controller handles actual fight decisions;
        # just return a signal that we should stay in the area
        return {"type": "wait", "duration": 1000}

    def _handle_loot_area(self, step: PlanStep, state: WorldState) -> Optional[Dict[str, Any]]:
        """Handle loot_area step. Loot corpses, advance when none left."""
        lootable = [i for i in state.nearby_items if i.get("is_corpse", False)]
        if not lootable:
            self.active_plan.advance()
            return None

        corpse = lootable[0]
        return {
            "type": "loot",
            "serial": corpse.get("serial"),
            "target": corpse.get("name", "corpse"),
        }

    def _handle_rest(self, step: PlanStep, state: WorldState) -> Optional[Dict[str, Any]]:
        """Handle rest step. Wait until health is full or time's up."""
        if state.health_pct >= 0.95:
            self.active_plan.advance()
            return None

        return {"type": "wait", "duration": 2000}
