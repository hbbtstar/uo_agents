"""
Action Executor - converts LLM decisions into game commands.

Parses the structured output from the LLM and creates command
dictionaries that the ClassicAssist bridge can execute.
"""

import re
from typing import Dict, Any, Optional, Tuple
import logging

logger = logging.getLogger(__name__)


class ActionExecutor:
    """Parses LLM output and creates executable game commands."""

    def __init__(self, locations: Dict[str, Dict[str, Any]]):
        """
        Args:
            locations: Dict mapping location names to coordinates
                       e.g. {"tavern": {"x": 1420, "y": 1710, "z": 0}}
        """
        self.locations = locations

        # Build a lookup for fuzzy location matching
        self._location_lookup = {}
        for key, data in locations.items():
            # Add the key itself
            self._location_lookup[key.lower()] = data
            # Add the display name if present
            if "name" in data:
                self._location_lookup[data["name"].lower()] = data

    def parse(self, llm_output: str) -> Tuple[str, str]:
        """
        Parse LLM output to extract action type and details.
        Handles various formats since small models are inconsistent.
        """
        llm_output = llm_output.strip()

        # Pattern 0: Bare action word with no details (WAIT., Move., etc)
        bare_match = re.match(r'^(?:ACTION:\s*)?(WAIT|MOVE|SAY)\.?$', llm_output, re.IGNORECASE)
        if bare_match:
            action = bare_match.group(1).upper()
            if action == "WAIT":
                return "WAIT", "observing"
            elif action == "MOVE":
                return "WAIT", "staying put"  # Can't move without destination
            else:
                return "WAIT", "thinking"

        # Pattern 1: Standard "TYPE | details" or "ACTION: TYPE | details"
        patterns = [
            r'(?:ACTION:\s*)?(\w+)\s*\|\s*(.+)',  # TYPE | details
            r'(?:ACTION:\s*)(\w+)\s*[:\-]\s*(.+)', # TYPE: details or TYPE - details
        ]

        for pattern in patterns:
            match = re.search(pattern, llm_output, re.IGNORECASE | re.DOTALL)
            if match:
                action_type = match.group(1).upper().strip()
                details = match.group(2).strip().strip('"\'')

                # Validate action type
                if action_type in ["SAY", "MOVE", "WAIT", "EMOTE", "USE", "ATTACK",
                                   "FLEE", "USE_POTION", "LOOT", "USE_SKILL"]:
                    return action_type, details

        # Pattern 2: "SAY <quoted text>" or 'SAY "text"'
        say_match = re.search(r'SAY\s*["\']?([^"\']+)["\']?', llm_output, re.IGNORECASE)
        if say_match:
            return "SAY", say_match.group(1).strip()

        # Pattern 3: Starts and ends with double quotes (proper quoted text)
        if llm_output.startswith('"') and llm_output.endswith('"'):
            return "SAY", llm_output.strip('"')

        # Pattern 4: Starts with double quote (dialogue)
        if llm_output.startswith('"'):
            text = llm_output.strip('"')
            return "SAY", text

        # Pattern 5: Contains dialogue markers (expanded list)
        lower = llm_output.lower()
        dialogue_markers = [
            "aye", "hail", "traveler", "farewell", "safe travels", "well met",
            "greetings", "hello", "good day", "good morrow", "welcome",
            "friend", "fellow", "stranger", "indeed", "nay", "yes", "no",
            "thank", "please", "sorry", "pardon", "excuse", "certainly",
            "craftsman", "smith", "blacksmith", "warrior", "mage",
        ]
        if any(word in lower for word in dialogue_markers):
            # Use whole text (don't try to extract quotes - apostrophes cause issues)
            return "SAY", llm_output

        # Pattern 6: Explicit action words
        if any(word in lower for word in ["walk", "move", "go to", "head to"]):
            # Try to extract destination
            dest_match = re.search(r'(?:to|toward)\s+(\w+)', llm_output, re.IGNORECASE)
            if dest_match:
                return "MOVE", dest_match.group(1)

        if any(word in lower for word in ["wave", "nod", "bow", "smile", "shrug"]):
            return "EMOTE", llm_output

        # Pattern 7: Looks like a conversational sentence (fallback)
        # If it starts with a capital letter and has multiple words, probably dialogue
        if llm_output and llm_output[0].isupper() and len(llm_output.split()) >= 3:
            if not any(cmd in lower for cmd in ["move", "walk", "attack", "use", "wait"]):
                return "SAY", llm_output

        # Default to wait
        logger.warning(f"Could not parse action from: {llm_output}")
        return "WAIT", "observing"

    def to_command(self, action_type: str, details: str) -> Optional[Dict[str, Any]]:
        """
        Convert parsed action to a command dict for the bridge.

        Returns:
            Command dict with 'type' and action-specific fields,
            or None if the action should be skipped.
        """
        if action_type == "SAY":
            # Clean up the speech
            text = self._clean_speech(details)
            if text:
                return {
                    "type": "say",
                    "text": text
                }

        elif action_type == "EMOTE":
            # Format emote text
            emote = self._format_emote(details)
            return {
                "type": "emote",
                "text": emote
            }

        elif action_type == "MOVE":
            # Resolve location name to coordinates
            coords = self._resolve_location(details)
            if coords:
                return {
                    "type": "move",
                    "x": coords["x"],
                    "y": coords["y"],
                    "z": coords["z"]
                }
            else:
                logger.warning(f"Unknown location: {details}")
                return None

        elif action_type == "WAIT":
            # No command needed, but we could add idle behavior
            return {
                "type": "wait",
                "duration": 1000  # ms
            }

        elif action_type == "USE":
            return {
                "type": "use",
                "target": details
            }

        elif action_type == "ATTACK":
            serial = self._extract_serial(details)
            return {
                "type": "attack",
                "target": details,
                "serial": serial,
            }

        elif action_type == "FLEE":
            # Flee toward home or a safe location
            coords = self._resolve_location(details) if details else None
            cmd = {"type": "flee"}
            if coords:
                cmd.update(coords)
            return cmd

        elif action_type == "USE_POTION":
            return {
                "type": "use_item",
                "item_type": "healing_potion",
            }

        elif action_type == "LOOT":
            serial = self._extract_serial(details)
            return {
                "type": "loot",
                "serial": serial,
                "target": details,
            }

        elif action_type == "USE_SKILL":
            return {
                "type": "use_skill",
                "skill": details,
            }

        return None

    def _extract_serial(self, details: str) -> Optional[int]:
        """Extract a serial number from details string if present."""
        if not details:
            return None
        # Try to parse as int directly (e.g. "12345")
        try:
            return int(details)
        except ValueError:
            pass
        # Look for serial in format "name (serial:12345)" or just digits
        match = re.search(r'(?:serial[:\s]*)(\d+)', details, re.IGNORECASE)
        if match:
            return int(match.group(1))
        return None

    def _clean_speech(self, text: str) -> str:
        """Clean up speech text for the game."""
        # Remove action prefixes that might have leaked
        text = re.sub(r'^(say|says|saying)[:\s]*', '', text, flags=re.IGNORECASE)

        # Remove surrounding quotes
        text = text.strip('"\'')

        # Truncate if too long (UO has message limits)
        max_length = 200
        if len(text) > max_length:
            text = text[:max_length-3] + "..."

        return text.strip()

    def _format_emote(self, text: str) -> str:
        """Format emote text."""
        # Remove common prefixes
        text = re.sub(r'^(emote|emotes|action)[:\s]*', '', text, flags=re.IGNORECASE)

        # Make sure it's in third person if needed
        text = text.strip()

        # Truncate
        max_length = 100
        if len(text) > max_length:
            text = text[:max_length-3] + "..."

        return text

    def _resolve_location(self, name: str) -> Optional[Dict[str, int]]:
        """
        Resolve a location name to coordinates.
        Supports fuzzy matching.
        """
        name_lower = name.lower().strip()

        # Direct match
        if name_lower in self._location_lookup:
            loc = self._location_lookup[name_lower]
            return {"x": loc["x"], "y": loc["y"], "z": loc["z"]}

        # Fuzzy match - check if name contains a known location
        for loc_name, loc_data in self._location_lookup.items():
            if loc_name in name_lower or name_lower in loc_name:
                return {"x": loc_data["x"], "y": loc_data["y"], "z": loc_data["z"]}

        return None


def parse_action(llm_output: str) -> Tuple[str, str]:
    """Convenience function for parsing without executor instance."""
    executor = ActionExecutor({})
    return executor.parse(llm_output)
