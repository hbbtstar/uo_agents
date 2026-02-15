"""
Goal Manager - manages a stack of goals for PC agents.

Goals represent high-level objectives like "Grow stronger through combat"
or "Accumulate gold". The GoalManager tracks active goals, marks completion,
and selects the next goal based on drive priorities.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Dict


class GoalStatus(Enum):
    PENDING = "pending"
    ACTIVE = "active"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class Goal:
    """A high-level goal for a PC agent."""
    name: str
    priority: float = 0.5  # 0-1, higher = more important
    status: GoalStatus = GoalStatus.PENDING
    steps: List[str] = field(default_factory=list)
    progress: float = 0.0  # 0-1 completion
    drive: str = ""  # Which drive this goal serves (survival, wealth, etc.)

    def activate(self):
        self.status = GoalStatus.ACTIVE

    def complete(self):
        self.status = GoalStatus.COMPLETED
        self.progress = 1.0

    def fail(self, reason: str = ""):
        self.status = GoalStatus.FAILED


# Mapping from goal text keywords to drives
GOAL_DRIVE_MAP = {
    "combat": "power",
    "fight": "power",
    "stronger": "power",
    "gold": "wealth",
    "loot": "wealth",
    "accumulate": "wealth",
    "explore": "exploration",
    "discover": "exploration",
    "travel": "exploration",
    "social": "social",
    "friend": "social",
    "talk": "social",
    "survive": "survival",
    "heal": "survival",
    "craft": "wealth",
    "mine": "wealth",
    "trade": "wealth",
    "sell": "wealth",
}


class GoalManager:
    """
    Manages goals for a PC agent.

    Goals are initialized from the archetype config and prioritized
    based on current drive urgency.
    """

    def __init__(self, goal_texts: List[str]):
        self.goals: List[Goal] = []
        for text in goal_texts:
            drive = self._infer_drive(text)
            self.goals.append(Goal(name=text, drive=drive))

        self.active_goal: Optional[Goal] = None

    def get_active_goal(self) -> Optional[Goal]:
        """Get the currently active goal."""
        return self.active_goal

    def select_goal(self, drive_urgency: Dict[str, float]) -> Optional[Goal]:
        """
        Select the best goal based on current drive urgency.

        Prioritizes goals whose drive has the highest urgency, among
        goals that are pending or active.
        """
        available = [g for g in self.goals if g.status in (GoalStatus.PENDING, GoalStatus.ACTIVE)]
        if not available:
            return self.active_goal

        # Score each goal by how well it matches current drive urgency
        def score(g: Goal) -> float:
            drive_score = drive_urgency.get(g.drive, 0.1)
            return drive_score + g.priority * 0.3

        best = max(available, key=score)

        # Switch to best goal if different from current
        if self.active_goal != best:
            if self.active_goal and self.active_goal.status == GoalStatus.ACTIVE:
                # Demote current goal back to pending (not failed)
                self.active_goal.status = GoalStatus.PENDING
            best.activate()
            self.active_goal = best

        return self.active_goal

    def complete_active(self):
        """Mark the active goal as completed and pick the next one."""
        if self.active_goal:
            self.active_goal.complete()
            self.active_goal = None

    def fail_active(self, reason: str = ""):
        """Mark the active goal as failed."""
        if self.active_goal:
            self.active_goal.fail(reason)
            self.active_goal = None

    def get_status(self) -> Dict:
        """Get goal manager status for debugging."""
        return {
            "active_goal": self.active_goal.name if self.active_goal else None,
            "goals": [
                {"name": g.name, "status": g.status.value, "drive": g.drive}
                for g in self.goals
            ],
        }

    @staticmethod
    def _infer_drive(goal_text: str) -> str:
        """Infer which drive a goal serves based on keywords."""
        lower = goal_text.lower()
        for keyword, drive in GOAL_DRIVE_MAP.items():
            if keyword in lower:
                return drive
        return "exploration"  # Default drive
