"""
LLM Planner - uses the LLM to generate goals for novel situations.

Called periodically (~every 60s) to re-evaluate strategic direction.
The LLM receives the agent's personality, current drives, and world state
summary, and suggests the next goal to pursue.
"""

import re
import time
import logging
from typing import Optional, Dict, Any, List

logger = logging.getLogger(__name__)


class LLMPlanner:
    """
    Uses the LLM model for periodic strategic goal re-evaluation.

    Only called every `interval` seconds to avoid excessive LLM calls.
    Falls back to drive-based goal selection if LLM is unavailable.
    """

    CUE = "YOUR NEXT GOAL:"

    def __init__(self, personality: str, speech_style: str = "",
                 archetype: str = "", interval: float = 60.0):
        self.personality = personality
        self.speech_style = speech_style
        self.archetype = archetype
        self.interval = interval
        self.last_evaluation: float = 0.0
        self.last_goal: Optional[str] = None

    def should_evaluate(self) -> bool:
        """Is it time for a strategic re-evaluation?"""
        return (time.time() - self.last_evaluation) >= self.interval

    async def generate_goal(self, llm_client, drives: Dict[str, float],
                            state_summary: str, current_goals: List[str]) -> Optional[str]:
        """
        Ask the LLM to suggest the next strategic goal.

        Returns a goal string or None if the LLM is unavailable.
        """
        if not self.should_evaluate():
            return self.last_goal

        self.last_evaluation = time.time()

        prefill_mode = getattr(llm_client, "prompt_mode", "ollama") == "chatml_prefill"
        prompt = self._build_prompt(drives, state_summary, current_goals,
                                    include_examples=not prefill_mode)

        try:
            # One short goal on one line; _parse_goal keeps only the first line.
            if prefill_mode:
                # Cue moves into the assistant turn; see OllamaClient.prompt_mode.
                suffix = "\n\n" + self.CUE
                assert prompt.endswith(suffix)
                # Open a quote: the examples are quoted, so the model writes
                # the goal text and closes it. Without this it echoed the
                # "(5-10 words)" format hint as the goal.
                response = await llm_client.generate(
                    prompt[: -len(suffix)], prefill=self.CUE + ' "',
                    use_smart=True, max_tokens=24, stop=["\n", '"'])
            else:
                response = await llm_client.generate(prompt, use_smart=True, max_tokens=24, stop=["\n"])
            goal = self._parse_goal(response)
            if goal:
                self.last_goal = goal
                logger.info(f"LLM suggested goal: {goal}")
                return goal
        except Exception as e:
            logger.warning(f"LLM planner failed: {e}")

        return self.last_goal

    def _build_prompt(self, drives: Dict[str, float],
                      state_summary: str, current_goals: List[str],
                      include_examples: bool = True) -> str:
        """
        Build the prompt for goal generation.

        Static instruction and examples first, per-call drives/situation/
        goals last, so Ollama's prefix cache covers the static part. See
        the layout note on Agent._build_decision_prompt.
        """
        drives_text = "\n".join(
            f"  {name}: {urgency:.1f}" for name, urgency in
            sorted(drives.items(), key=lambda x: x[1], reverse=True)
        )
        goals_text = "\n".join(f"  - {g}" for g in current_goals) if current_goals else "  (none)"

        # Quoted examples plus an open-quote prefill made the model copy
        # example #1 as its goal, every time. Prefill mode leaves them out.
        examples = """ Examples:
- "Hunt skeletons in Despise dungeon"
- "Mine ore at the cave"
- "Visit the tavern and socialize"
- "Buy healing potions from vendor"
- "Explore Destard entrance"
""" if include_examples else "\n"

        return f"""You are {self.archetype or 'an adventurer'} in Ultima Online.
{self.personality}

Based on your personality and current drives, what should your NEXT immediate goal be?
Reply with ONE short goal (5-10 words).{examples}
CURRENT DRIVE URGENCY (0-1, higher = more pressing):
{drives_text}

CURRENT SITUATION:
{state_summary}

EXISTING GOALS:
{goals_text}

YOUR NEXT GOAL:"""

    def _parse_goal(self, response: str) -> Optional[str]:
        """Extract a clean goal string from the LLM response."""
        if not response:
            return None

        # Clean up: take first line, strip quotes and prefixes
        goal = response.strip().split("\n")[0]
        goal = goal.strip('"\'- ')

        # Remove common LLM artifacts
        for prefix in ["Goal:", "Next goal:", "My goal:", "I want to", "I should"]:
            if goal.lower().startswith(prefix.lower()):
                goal = goal[len(prefix):].strip()

        # Validate: should be a short phrase, not an echoed format hint
        if len(goal) < 3 or len(goal) > 100 or re.fullmatch(r"\(.*\)", goal):
            return None

        return goal
