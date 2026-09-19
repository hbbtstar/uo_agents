"""
Core Agent class - the brain of each UO character.

Implements a simplified version of the Stanford Generative Agents architecture:
- Memory stream: stores observations as natural language
- Retrieval: gets relevant memories based on recency + importance
- Planning: uses LLM to decide actions based on perception + memory
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import List, Optional, Dict, Any
import re


@dataclass
class Observation:
    """A single memory in the agent's memory stream."""
    timestamp: datetime
    type: str  # "saw", "heard", "said", "did", "felt"
    description: str
    importance: int = 5  # 1-10 scale

    def __str__(self) -> str:
        return f"[{self.type}] {self.description}"


@dataclass
class Agent:
    """
    An autonomous agent that perceives, thinks, and acts in Ultima Online.
    Supports both NPC and PC agent types.
    """
    name: str
    personality: str
    goals: List[str]
    speech_style: str = ""
    knowledge: List[str] = field(default_factory=list)
    home_location: str = ""

    # Agent type: "npc" (existing behavior) or "pc" (autonomous adventurer)
    agent_type: str = "npc"
    archetype: str = ""

    # PC-specific: personality traits (0-1 floats)
    personality_traits: Dict[str, float] = field(default_factory=dict)

    # PC-specific: drive weights for goal prioritization
    drive_weights: Dict[str, float] = field(default_factory=dict)

    # PC-specific: combat configuration
    combat_config: Dict[str, Any] = field(default_factory=dict)

    # Memory stream - the core of the architecture
    memories: List[Observation] = field(default_factory=list)
    # Location keys the executor can resolve; set by the coordinator.
    # Only used by the two-step decision path to pick a MOVE target.
    known_locations: List[str] = field(default_factory=list)

    # Current state
    current_location: str = ""
    current_plan: List[str] = field(default_factory=list)
    last_action: Optional[str] = None

    # Relationships: name -> sentiment (-100 to 100)
    relationships: Dict[str, int] = field(default_factory=dict)

    # Conversation tracking
    in_conversation_with: Optional[str] = None
    conversation_turns: int = 0

    @property
    def is_pc(self) -> bool:
        return self.agent_type == "pc"

    def perceive(self, game_state: Dict[str, Any]) -> str:
        """
        Convert raw game state into natural language perception.
        This is what the agent "sees" and "hears".
        """
        parts = []

        # Location awareness
        loc = game_state.get('location', 'unknown')
        parts.append(f"You are at {loc}.")

        # Health status (if relevant)
        health = game_state.get('health', 100)
        max_health = game_state.get('max_health', 100)
        if health < max_health * 0.5:
            parts.append(f"You are wounded ({health}/{max_health} health).")

        # Nearby players - this is the key social perception
        nearby = game_state.get('nearby_players', [])
        if nearby:
            player_descriptions = []
            for p in nearby[:5]:  # Limit to 5 nearest
                name = p.get('name', 'someone')
                distance = p.get('distance', 0)

                if distance <= 2:
                    player_descriptions.append(f"{name} (right next to you)")
                elif distance <= 5:
                    player_descriptions.append(f"{name} (nearby)")
                else:
                    player_descriptions.append(f"{name} (in the distance)")

            parts.append(f"You see: {', '.join(player_descriptions)}.")
        else:
            parts.append("No one else is around.")

        # Recent chat - most important for social interaction
        recent_chat = game_state.get('recent_chat', [])
        if recent_chat:
            parts.append("You heard:")
            for msg in recent_chat[-3:]:  # Last 3 messages
                speaker = msg.get('speaker', 'Someone')
                text = msg.get('text', '')
                parts.append(f'  {speaker}: "{text}"')

        # Nearby items of interest (abbreviated)
        items = game_state.get('nearby_items', [])
        if items:
            item_names = [i.get('name', 'item') for i in items[:3]]
            parts.append(f"Items nearby: {', '.join(item_names)}.")

        return "\n".join(parts)

    def perceive_full(self, world_state) -> str:
        """
        Rich perception for PC agents. Includes health, mana, combat state,
        inventory, and hostiles -- all the info a player would see on their HUD.

        Args:
            world_state: a WorldState dataclass instance
        """
        parts = []

        # Location
        parts.append(f"You are at {world_state.location}.")

        # Vitals
        parts.append(
            f"Health: {world_state.health}/{world_state.max_health} ({world_state.health_pct:.0%}) | "
            f"Mana: {world_state.mana}/{world_state.max_mana} | "
            f"Stamina: {world_state.stamina}/{world_state.max_stamina}"
        )

        # Combat state
        if world_state.combat.in_combat:
            parts.append("You are IN COMBAT!")
            attackers = world_state.enemies_attacking
            if attackers:
                atk_names = [f"{a.name} (dist:{a.distance})" for a in attackers]
                parts.append(f"Attacking you: {', '.join(atk_names)}")

        # Hostiles
        enemies = world_state.enemies_nearby
        if enemies:
            enemy_descs = [
                f"{e.name} (dist:{e.distance}, hp:{e.health_pct:.0%})" for e in enemies[:5]
            ]
            parts.append(f"Hostile: {', '.join(enemy_descs)}")

        # Friendlies / players
        if world_state.nearby_players:
            player_descs = [
                f"{p.name} (dist:{p.distance})" for p in world_state.nearby_players[:5]
            ]
            parts.append(f"Players nearby: {', '.join(player_descs)}")

        # Inventory summary
        inv = world_state.inventory
        parts.append(
            f"Gold: {inv.gold} | Heal potions: {inv.healing_potions} | "
            f"Weapon: {inv.equipped_weapon or 'none'}"
        )

        # Items
        items = world_state.nearby_items
        if items:
            item_descs = []
            for i in items[:5]:
                desc = i.get("name", "item")
                if i.get("is_corpse"):
                    desc += " [corpse]"
                item_descs.append(desc)
            parts.append(f"Items nearby: {', '.join(item_descs)}")

        # Chat
        if world_state.recent_chat:
            parts.append("You heard:")
            for msg in world_state.recent_chat[-3:]:
                speaker = msg.get("speaker", "Someone")
                text = msg.get("text", "")
                parts.append(f'  {speaker}: "{text}"')

        return "\n".join(parts)

    # The cue is the last line of each prompt: the token the model continues
    # from. In "ollama" prompt mode it stays at the end of the prompt exactly
    # as before; in "chatml_prefill" mode it opens the assistant turn.
    DECISION_CUE = "ACTION:"
    REPLY_CUE = "Your reply:"
    # Second-step instructions appended to the decision body (prefill mode).
    LINE_SUFFIX = ("You decided to speak to whoever is nearby. Say ONE short sentence "
                   "in character. Just the dialogue: no narration, no stage directions.")
    DESTINATION_SUFFIX = ("You decided to go somewhere else. Choose ONE destination from "
                          "this list and reply with just its name:")

    async def think(self, perception: str, llm_client, game_state: dict = None) -> str:
        """
        Decide what to do based on perception and memory.
        Returns a raw action string for the executor to parse.
        """
        mode = getattr(llm_client, "prompt_mode", "ollama")

        # Check if someone just spoke to us - if so, we MUST reply
        recent_chat = game_state.get("recent_chat", []) if game_state else []
        if recent_chat:
            # Someone spoke - use reply prompt (forces SAY)
            last_msg = recent_chat[-1]
            speaker = last_msg.get("speaker", "Someone")
            text = last_msg.get("text", "")
            if mode == "chatml_prefill":
                # Same cached prefix as every other call this NPC makes; only
                # the situation, the message and the instruction are new.
                line = await llm_client.generate(
                    self._speech_prompt(
                        perception,
                        f'{speaker} just said to you: "{text}"\n\n'
                        "Reply in character with ONE short sentence. Just the dialogue: "
                        "no narration, no stage directions."),
                    prefill=self._speech_prefill(), max_tokens=40, stop=["\n", '"'])
                line = self._clean_line(line)
                return f"SAY | {line}" if line else "WAIT | listening"
            prompt = self._build_reply_prompt(speaker, text)
            # One sentence of dialogue; measured avg 15-22 tokens.
            response = await llm_client.generate(prompt, max_tokens=40, stop=["\n"])
            return response.strip()

        # No one spoke - use general decision prompt
        if mode == "chatml_prefill":
            return await self._think_two_step(
                self._decision_body(perception), perception, llm_client)

        prompt = self._build_decision_prompt(perception, self._memory_text(perception))
        # Stop at the first newline: the answer is one line, and anything
        # after it is narration the parser discards.
        response = await llm_client.generate(prompt, max_tokens=32, stop=["\n"])
        return response.strip()

    def _memory_text(self, perception: str) -> str:
        relevant = self._retrieve_memories(perception, k=5)
        if relevant:
            return "\n".join(f"- {m.description}" for m in relevant)
        return "(No relevant memories yet)"

    def _decision_body(self, perception: str) -> str:
        """
        The decision prompt without its cue: the one prefix every prefill
        mode call for this NPC extends.

        Measured: routing a differently-shaped line prompt through an NPC's
        slot evicted its decision state, and the next decision re-prefilled
        ~250 tokens (~2s for a 4-token WAIT). Extending one body keeps every
        call on the same cached prefix.
        """
        # No format examples here: the verb call does not need them, and
        # live they leaked verbatim into speech ("Aye, fine steel here" from
        # a tavern keeper).
        return self._strip_cue(
            self._build_decision_prompt(perception, self._memory_text(perception),
                                        include_examples=False),
            self.DECISION_CUE)

    async def _think_two_step(self, body: str, perception: str, llm_client) -> str:
        """
        Typed verb first, then generate only what the verb needs.

        Qwen3 answers the decision prompt with a bare verb followed by
        reasoning prose, never "SAY | text". So: a 4-token verb call (most
        ticks end here at WAIT), then a line call only for SAY and a
        destination call only for MOVE. Measured judgment on "player is
        right next to you": 24/24 SAY, vs 0/8 for qwen2.5.
        """
        verb_raw = await llm_client.generate(
            body, prefill=self.DECISION_CUE, max_tokens=4, stop=["\n"])
        first = verb_raw.strip().split()[0] if verb_raw.strip() else ""
        verb = re.sub(r"[^A-Z]", "", first.upper())

        if verb == "SAY":
            line = await llm_client.generate(
                self._speech_prompt(perception, self.LINE_SUFFIX),
                prefill=self._speech_prefill(), max_tokens=40, stop=["\n", '"'])
            line = self._clean_line(line)
            return f"SAY | {line}" if line else "WAIT | keeps working"

        if verb == "MOVE":
            # Live run: agents at the forge chose "britain_forge". Offer
            # only places they are not already standing.
            here = getattr(self, "current_location", "") or ""
            candidates = [k for k in self.known_locations if k != here]
            if not candidates:
                return "WAIT | staying put"
            raw = await llm_client.generate(
                self._speech_prompt(
                    perception, f"{self.DESTINATION_SUFFIX}\n{', '.join(candidates)}"),
                prefill="DESTINATION:", max_tokens=8, stop=["\n"])
            dest = self._match_location(raw, candidates)
            return f"MOVE | {dest}" if dest else "WAIT | staying put"

        return "WAIT | keeps working"

    def _speech_prefill(self) -> str:
        """
        Open the quote for the model. With a bare "Mira:" it continued the
        persona description; with the quote open it speaks and closes it,
        and the closing quote is the stop sequence.
        """
        return f'{self.name} says: "'

    @staticmethod
    def _strip_cue(prompt: str, cue: str) -> str:
        """Remove the trailing cue line so it can be moved into the prefill."""
        suffix = "\n\n" + cue
        assert prompt.endswith(suffix), f"prompt does not end with {cue!r}"
        return prompt[: -len(suffix)]

    @staticmethod
    def _clean_line(text: str) -> str:
        """
        One line of dialogue: drop stage directions and wrapping quotes.

        Seen live: '*nods* "Well met."', 'the *Codex* of', and
        'What's your business?" (gruff but warm, eyes fixed on...)' -- a
        closing quote the model never opened, followed by narration.
        """
        text = (text or "").strip()
        # Stage directions sit at the ends (*nods*, *gently*). Emphasis in
        # the middle keeps its words: stripping *Codex* left "the  of the".
        text = re.sub(r"^(?:\*[^*]*\*\s*)+", "", text)
        text = re.sub(r"(?:\s*\*[^*]*\*)+$", "", text)
        text = text.replace("*", "")
        # Quoted speech: keep what is inside the quotes. Unopened closing
        # quote: keep what came before it. Either way narration after the
        # quote is dropped.
        m = re.match(r'^["\u201c](.*?)["\u201d](?:\s|$)', text)
        if m:
            text = m.group(1)
        elif not text.startswith(('"', "\u201c")):
            text = re.split(r'["\u201d]', text, maxsplit=1)[0]
        # Trailing parenthetical narration: (gruff but warm)
        text = re.sub(r"\s*\([^)]*\)\s*$", "", text)
        return text.strip().strip('"\u201c\u201d').strip("\u2014\u2013- ").strip()

    @staticmethod
    def _match_location(raw: str, candidates: List[str]) -> Optional[str]:
        """Map the model's destination text onto one of the candidate keys."""
        want = (raw or "").strip().strip('"\'.').lower()
        if not want:
            return None
        for key in candidates:
            if want in (key.lower(), key.lower().replace("_", " ")):
                return key
        for key in candidates:
            k = key.lower()
            if want in k or k.replace("_", " ") in want:
                return key
        return None

    def _build_reply_prompt(self, speaker: str, message: str) -> str:
        """Build a focused prompt for replying to someone."""
        # Static instruction before the dynamic message: see the layout
        # note on _build_decision_prompt.
        return f"""You are {self.name}, a {self.home_location or 'worker'}. {self.personality}

Reply in character with ONE short sentence. Just the dialogue, no action prefix.

{speaker} just said to you: "{message}"

Your reply:"""

    def _static_prefix(self, include_examples: bool = True) -> str:
        """
        Persona, goals and rules: the part of every prompt that never changes
        per tick. In prefill mode every call this NPC makes extends this
        exact text, so Ollama keeps it cached and only the tail is prefilled.
        """
        goals_text = "\n".join([f"- {g}" for g in self.goals])

        examples = """
EXAMPLES:
- "Hail!" heard → SAY | Well met, traveler!
- "Got swords?" heard → SAY | Aye, fine steel here.
- "Farewell!" heard → SAY | Safe travels!
- alone, nothing happening → WAIT | keeps working
- alone, wants to leave → MOVE | tavern
""" if include_examples else ""

        return f"""You are {self.name}. {self.personality}

{self.speech_style}

YOUR GOALS:
{goals_text}

What do you do? Pick ONE action type: SAY, WAIT, or MOVE.

IF someone spoke to you → you MUST use SAY to reply
IF someone is nearby but silent → SAY a short greeting (never MOVE away from them)
IF someone is only in the distance → WAIT, do not shout across the area
IF alone and bored → use MOVE to go somewhere (tavern, market)
IF working → use WAIT
{examples}"""

    def _build_decision_prompt(self, perception: str, memory_text: str,
                               include_examples: bool = True) -> str:
        """
        Construct the prompt for decision-making.

        Layout matters for speed: everything static (persona, goals, rules,
        examples) comes first, everything per-tick (memories, situation)
        last. Ollama caches the KV state of a prompt's prefix, so only the
        tail is re-evaluated. Measured 1.9s -> 0.6-0.7s per call from this
        reorder alone. Do not move the rules back below the situation.
        """
        return f"""{self._static_prefix(include_examples)}
RECENT MEMORIES:
{memory_text}

CURRENT SITUATION:
{perception}

ACTION:"""

    def _speech_prompt(self, perception: str, instruction: str) -> str:
        """
        Prompt for a spoken line: static prefix + situation + instruction.

        Deliberately no RECENT MEMORIES. Memories hold what this NPC last
        said, and under a '<name> says: "' prefill the model copied its own
        previous line verbatim, tick after tick, whatever was asked.
        """
        return f"""{self._static_prefix(include_examples=False)}
CURRENT SITUATION:
{perception}

{instruction}"""

    def _retrieve_memories(self, query: str, k: int = 5) -> List[Observation]:
        """
        Retrieve the most relevant memories.

        Uses a simple scoring based on:
        - Recency: newer memories score higher
        - Importance: more important memories score higher

        TODO: Add semantic similarity with embeddings in Phase 2
        """
        if not self.memories:
            return []

        scored = []
        now = datetime.now()

        for mem in self.memories:
            # Recency score: exponential decay over hours
            age_hours = (now - mem.timestamp).total_seconds() / 3600
            recency_score = 1.0 / (1 + age_hours)

            # Importance score: normalized to 0-1
            importance_score = mem.importance / 10.0

            # Combined score (weight recency slightly higher for responsiveness)
            score = recency_score * 0.6 + importance_score * 0.4
            scored.append((score, mem))

        # Sort by score descending
        scored.sort(key=lambda x: x[0], reverse=True)

        return [mem for _, mem in scored[:k]]

    def observe(self, description: str, obs_type: str = "saw", importance: int = 5):
        """Add a new observation to the memory stream."""
        obs = Observation(
            timestamp=datetime.now(),
            type=obs_type,
            description=description,
            importance=importance
        )
        self.memories.append(obs)

        # Keep memory bounded (prevent unbounded growth)
        max_memories = 500
        if len(self.memories) > max_memories:
            # Keep most important + most recent
            self.memories.sort(key=lambda m: (m.importance, m.timestamp))
            self.memories = self.memories[-max_memories:]

    def heard(self, speaker: str, message: str):
        """Record hearing someone speak."""
        # Determine importance based on whether it might be directed at us
        importance = 7 if self.name.lower() in message.lower() else 5

        self.observe(
            f'{speaker} said: "{message}"',
            obs_type="heard",
            importance=importance
        )

        # Track conversation state
        if self.name.lower() in message.lower() or self.in_conversation_with == speaker:
            self.in_conversation_with = speaker
            self.conversation_turns += 1

    def said(self, message: str):
        """Record something we said."""
        self.observe(
            f'You said: "{message}"',
            obs_type="said",
            importance=6
        )
        self.last_action = f"SAY | {message}"

    def did(self, action: str):
        """Record an action we took."""
        self.observe(
            f"You {action}",
            obs_type="did",
            importance=4
        )
        self.last_action = action

    def update_relationship(self, name: str, delta: int):
        """Adjust relationship sentiment with someone."""
        current = self.relationships.get(name, 0)
        new_value = max(-100, min(100, current + delta))
        self.relationships[name] = new_value

    def get_relationship(self, name: str) -> int:
        """Get current sentiment toward someone."""
        return self.relationships.get(name, 0)

    def get_status(self) -> Dict[str, Any]:
        """Get agent status for debugging/monitoring."""
        return {
            "name": self.name,
            "location": self.current_location,
            "memory_count": len(self.memories),
            "in_conversation": self.in_conversation_with,
            "last_action": self.last_action,
            "relationships": dict(self.relationships),
        }
