"""
TypeSafe-backed action parsing (optional, opt-in).

The regex ladder in ActionExecutor handles well-formed model output fine:
"SAY | Aye, fine steel here" parses unambiguously and for free. Where it
struggles is everything after that -- a small model that replies "Aye, fine
steel here" with no prefix, or "head for the tavern in Britain" that the
destination regex can't extract. Those cases currently fall through to keyword
guessing against a hardcoded word list, then default to WAIT.

This module replaces only that guessing step with a typed judgment. The
unambiguous patterns still short-circuit before we ever make a network call,
so this costs nothing on the ticks where the small model behaved.

Disabled by default. Set typesafe.enabled in config.yaml and export
TYPESAFE_API_KEY to turn it on; with it off the stack stays fully local.
"""

import logging
import os
from typing import Any, Dict, Optional, Tuple

logger = logging.getLogger(__name__)

# Action types this parser can return. Deliberately narrow: these are the
# actions the NPC decision prompt actually asks for. Combat verbs (ATTACK,
# FLEE, USE_POTION) come from the rule-based CombatController, not from
# parsing model text, so they are not options here.
ACTION_CRITERIA = {
    "SAY": (
        "The text is dialogue meant to be spoken aloud to someone nearby -- "
        "a greeting, a reply, an answer to a question, or a remark in character."
    ),
    "MOVE": (
        "The text expresses an intent to travel somewhere else, such as walking "
        "to a shop, heading to a dungeon, or leaving the current location."
    ),
    "EMOTE": (
        "The text describes a physical gesture rather than speech or travel -- "
        "waving, nodding, bowing, shrugging, smiling."
    ),
    "WAIT": (
        "The text expresses no action: staying put, continuing current work, "
        "observing, or it is incoherent filler with no discernible intent."
    ),
}

# Returned when the text implies travel but names no location we know.
UNKNOWN_DESTINATION = "unknown"


class TypeSafeParser:
    """
    Resolves ambiguous model output into a typed action.

    Asks two questions in a single request: which action the text expresses,
    and (speculatively) which known location it is heading for. The
    destination answer is only read when the action comes back MOVE -- it
    rides along for free rather than costing a second round trip.
    """

    def __init__(
        self,
        locations: Dict[str, Dict[str, Any]],
        api_key: Optional[str] = None,
        model: Optional[str] = None,
        timeout: float = 5.0,
        min_confidence: float = 0.0,
    ):
        """
        Args:
            locations: Same location dict ActionExecutor gets; becomes the
                       closed set of destinations the model can choose from.
                       An optional `description` per location sharpens the
                       match for text that implies a place without naming it.
            api_key: Falls back to the TYPESAFE_API_KEY environment variable.
            model: Optional model override, else the SDK default.
            timeout: Per-request timeout. Kept short -- this sits in the
                     agent tick loop and a slow answer is worse than a
                     fallback to the regex path.
            min_confidence: Below this, we decline and let the regex ladder
                            answer instead. Defaults to 0 (always accept):
                            picking WAIT over EMOTE for a game NPC is a
                            harmless miss, and the regex fallback it defers
                            to is the weaker guess. Raise it if you would
                            rather have the old behavior on close calls.
        """
        self.locations = locations
        self.model = model
        self.timeout = timeout
        self.min_confidence = min_confidence
        self._api_key = api_key or os.environ.get("TYPESAFE_API_KEY")
        self._client = None
        self._disabled_reason: Optional[str] = None

        self._destination_criteria = self._build_destination_criteria(locations)

    @staticmethod
    def _build_destination_criteria(
        locations: Dict[str, Dict[str, Any]]
    ) -> Dict[str, Optional[str]]:
        """
        Turn the config location table into a closed set of choices.

        The model picks a canonical key, so _resolve_location() gets a direct
        hit instead of falling through to substring matching.
        """
        criteria: Dict[str, Optional[str]] = {}
        for key, data in locations.items():
            display = data.get("name", key.replace("_", " "))
            # A bare name only matches text that names the place. An optional
            # `description` in config lets "somewhere warm to drink" reach the
            # tavern -- worth adding for anywhere with an obvious purpose.
            purpose = data.get("description")
            criteria[key] = f"{display}. {purpose}" if purpose else f"{display}."
        # A no-match outcome, so "let us go somewhere else" does not get
        # forced onto whichever location is least wrong.
        criteria[UNKNOWN_DESTINATION] = (
            "The text does not name any of the locations above, or names "
            "somewhere else entirely."
        )
        return criteria

    def _get_client(self):
        """Lazily build the async client. Returns None if unusable."""
        if self._disabled_reason:
            return None
        if self._client is not None:
            return self._client

        if not self._api_key:
            self._disabled_reason = (
                "TYPESAFE_API_KEY is not set; falling back to regex parsing"
            )
            logger.warning(self._disabled_reason)
            return None

        try:
            from typesafe_sdk import AsyncTypeSafeClient
        except ImportError:
            self._disabled_reason = (
                "typesafe-sdk is not installed (pip install typesafe-sdk); "
                "falling back to regex parsing"
            )
            logger.warning(self._disabled_reason)
            return None

        kwargs: Dict[str, Any] = {"api_key": self._api_key, "timeout": self.timeout}
        if self.model:
            kwargs["model"] = self.model
        self._client = AsyncTypeSafeClient(**kwargs)
        logger.info("TypeSafe action parsing enabled")
        return self._client

    async def parse(
        self, llm_output: str, context: Optional[str] = None
    ) -> Optional[Tuple[str, str]]:
        """
        Resolve ambiguous text into (action_type, details).

        Returns None whenever we cannot answer -- no key, no SDK, API error,
        or confidence below the floor. The caller falls back to the regex
        ladder, so a failure here degrades to today's behavior rather than
        breaking the tick.
        """
        if not llm_output or not llm_output.strip():
            return None

        client = self._get_client()
        if client is None:
            return None

        from typesafe_sdk import Choice, TypeSafeError

        state: Dict[str, Any] = {"model_output": llm_output.strip()}
        if context:
            state["situation"] = context

        questions = {
            "action": Choice(
                instructions=(
                    "`model_output` is what a character in Ultima Online just "
                    "decided to do, written loosely. Which single action does "
                    "it express?"
                ),
                criteria=ACTION_CRITERIA,
            ),
            # Speculative: only read when action == MOVE. Asked now because it
            # shares the same state and costs no extra round trip.
            "destination": Choice(
                instructions=(
                    "Assuming `model_output` expresses travel, which location "
                    "is the character heading to?"
                ),
                criteria=self._destination_criteria,
            ),
        }

        try:
            result = await client.system_one(state, questions)
        except TypeSafeError as e:
            logger.warning(f"TypeSafe parse failed ({type(e).__name__}): {e}")
            return None
        except Exception as e:
            logger.warning(f"TypeSafe parse failed unexpectedly: {e}")
            return None

        answer = result.choices["action"]
        if answer.confidence < self.min_confidence:
            logger.debug(
                f"TypeSafe confidence {answer.confidence:.2f} below "
                f"{self.min_confidence:.2f}; deferring to regex"
            )
            return None

        action = answer.choice.upper()
        logger.debug(
            f"TypeSafe parsed {action} (confidence {answer.confidence:.2f}) "
            f"from: {llm_output[:60]!r}"
        )

        if action == "MOVE":
            destination = result.choices["destination"].choice
            if destination == UNKNOWN_DESTINATION:
                # Travel intent with nowhere to go. Same outcome the regex
                # path reaches, but for a reason we can see in the log.
                logger.debug("MOVE with no known destination; staying put")
                return "WAIT", "staying put"
            return "MOVE", destination

        if action == "WAIT":
            return "WAIT", "observing"

        # SAY and EMOTE both carry the original text through: the model
        # classified it, it did not rewrite it.
        return action, llm_output.strip()

    async def aclose(self):
        """Close the underlying HTTP client."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None
