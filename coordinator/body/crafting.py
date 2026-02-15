"""
Crafting Controller - manages gathering and crafting sessions.

Handles skill-based activities like mining, blacksmithing, tailoring, etc.
Plans crafting sessions based on available resources and skill levels.
"""

from dataclasses import dataclass, field
from typing import Dict, Any, Optional, List

from senses.world_state import WorldState


@dataclass
class CraftingSession:
    """Tracks an active crafting/gathering session."""
    skill: str          # e.g. "mining", "blacksmithing", "tailoring"
    location: str       # Where to do it
    ticks_spent: int = 0
    max_ticks: int = 20
    items_gathered: int = 0

    @property
    def is_complete(self) -> bool:
        return self.ticks_spent >= self.max_ticks


class CraftingController:
    """
    Manages gathering and crafting activities.

    Skills supported:
    - mining: Gather ore at mining locations
    - blacksmithing: Craft weapons/armor at forges
    - tailoring: Craft cloth items
    - lumberjacking: Gather wood
    """

    # Skill -> required location type
    SKILL_LOCATIONS = {
        "mining": ["mining_cave", "mine"],
        "blacksmithing": ["britain_forge", "forge"],
        "tailoring": ["market"],
        "lumberjacking": ["forest"],
    }

    def __init__(self, skills: List[str] = None, personality_traits: Dict[str, float] = None):
        self.skills = skills or []
        self.traits = personality_traits or {}
        self.active_session: Optional[CraftingSession] = None

    def can_craft(self, state: WorldState) -> bool:
        """Can we craft at current location?"""
        if not self.skills:
            return False
        if state.combat.in_combat:
            return False

        location = state.location.lower()
        for skill in self.skills:
            valid_locs = self.SKILL_LOCATIONS.get(skill, [])
            if any(loc in location for loc in valid_locs):
                return True
        return False

    def get_craft_skill(self, state: WorldState) -> Optional[str]:
        """Get the best crafting skill for current location."""
        location = state.location.lower()
        for skill in self.skills:
            valid_locs = self.SKILL_LOCATIONS.get(skill, [])
            if any(loc in location for loc in valid_locs):
                return skill
        return None

    def start_session(self, skill: str, location: str) -> CraftingSession:
        """Start a new crafting session."""
        self.active_session = CraftingSession(
            skill=skill,
            location=location,
            max_ticks=20,
        )
        return self.active_session

    def tick(self, state: WorldState) -> Optional[Dict[str, Any]]:
        """Advance the current crafting session by one tick."""
        if not self.active_session:
            return None

        if self.active_session.is_complete:
            self.active_session = None
            return None

        self.active_session.ticks_spent += 1

        # Return the appropriate skill command
        skill = self.active_session.skill
        if skill == "mining":
            return {"type": "use_skill", "skill": "Mining"}
        elif skill == "blacksmithing":
            return {"type": "use_skill", "skill": "Blacksmithing"}
        elif skill == "tailoring":
            return {"type": "use_skill", "skill": "Tailoring"}
        elif skill == "lumberjacking":
            return {"type": "use_skill", "skill": "Lumberjacking"}

        return {"type": "wait", "duration": 2000}

    def plan_craft_session(self, skill: str, location: str) -> List[Dict[str, str]]:
        """Plan a crafting session: travel to location, craft, return."""
        return [
            {"action": "travel", "target": location},
            {"action": "craft", "skill": skill, "ticks": "20"},
            {"action": "travel", "target": "britain_bank"},
        ]
