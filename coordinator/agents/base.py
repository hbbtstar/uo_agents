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

    async def think(self, perception: str, llm_client, game_state: dict = None) -> str:
        """
        Decide what to do based on perception and memory.
        Returns a raw action string from the LLM.
        """
        # Check if someone just spoke to us - if so, we MUST reply
        recent_chat = game_state.get("recent_chat", []) if game_state else []
        if recent_chat:
            # Someone spoke - use reply prompt (forces SAY)
            last_msg = recent_chat[-1]
            speaker = last_msg.get("speaker", "Someone")
            text = last_msg.get("text", "")
            prompt = self._build_reply_prompt(speaker, text)
            max_tokens = 48   # one sentence of dialogue; measured avg 15-22
        else:
            # No one spoke - use general decision prompt
            relevant_memories = self._retrieve_memories(perception, k=5)
            if relevant_memories:
                memory_text = "\n".join([f"- {m.description}" for m in relevant_memories])
            else:
                memory_text = "(No relevant memories yet)"
            prompt = self._build_decision_prompt(perception, memory_text)
            max_tokens = 32   # "WAIT", "MOVE | tavern", or a short greeting

        # Get LLM response. Stop at the first newline: the answer is one
        # line, and anything after it is narration the parser discards.
        response = await llm_client.generate(prompt, max_tokens=max_tokens, stop=["\n"])

        return response.strip()

    def _build_reply_prompt(self, speaker: str, message: str) -> str:
        """Build a focused prompt for replying to someone."""
        # Static instruction before the dynamic message: see the layout
        # note on _build_decision_prompt.
        return f"""You are {self.name}, a {self.home_location or 'worker'}. {self.personality}

Reply in character with ONE short sentence. Just the dialogue, no action prefix.

{speaker} just said to you: "{message}"

Your reply:"""

    def _build_decision_prompt(self, perception: str, memory_text: str) -> str:
        """
        Construct the prompt for decision-making.

        Layout matters for speed: everything static (persona, goals, rules,
        examples) comes first, everything per-tick (memories, situation)
        last. Ollama caches the KV state of a prompt's prefix, so only the
        tail is re-evaluated. Measured 1.9s -> 0.6-0.7s per call from this
        reorder alone. Do not move the rules back below the situation.
        """

        goals_text = "\n".join([f"- {g}" for g in self.goals])

        return f"""You are {self.name}. {self.personality}

{self.speech_style}

YOUR GOALS:
{goals_text}

What do you do? Pick ONE action type: SAY, WAIT, or MOVE.

IF someone spoke to you → you MUST use SAY to reply
IF alone and bored → use MOVE to go somewhere (tavern, market)
IF working → use WAIT

EXAMPLES:
- "Hail!" heard → SAY | Well met, traveler!
- "Got swords?" heard → SAY | Aye, fine steel here.
- "Farewell!" heard → SAY | Safe travels!
- alone, nothing happening → WAIT | keeps working
- alone, wants to leave → MOVE | tavern

RECENT MEMORIES:
{memory_text}

CURRENT SITUATION:
{perception}

ACTION:"""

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
