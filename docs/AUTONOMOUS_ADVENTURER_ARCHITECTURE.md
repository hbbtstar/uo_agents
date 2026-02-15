# Autonomous Adventurer Architecture

> "Be bold, like our adventurer NPCs"

## Vision

Create fully autonomous agents that behave like real players:
- Wake up, plan their day
- Travel the world with purpose
- Fight monsters, loot treasure
- Manage resources (health, gold, gear)
- Socialize with players and each other
- Tell stories about their adventures
- Form emergent relationships and grudges

---

## System Overview

```
┌────────────────────────────────────────────────────────────────────────────┐
│                        AUTONOMOUS AGENT SYSTEM                              │
│                                                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         SOUL (Identity Layer)                        │   │
│  │  • Personality: brave, cautious, greedy, noble                      │   │
│  │  • Background: ex-soldier, aspiring mage, treasure hunter           │   │
│  │  • Relationships: friends, rivals, enemies                          │   │
│  │  • Memories: past adventures, deaths, victories                     │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                        │
│                                    ▼                                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         MIND (Decision Layer)                        │   │
│  │                                                                      │   │
│  │   ┌──────────────┐    ┌──────────────┐    ┌──────────────┐         │   │
│  │   │   DRIVES     │    │    GOALS     │    │   PLANNER    │         │   │
│  │   │              │ ─► │              │ ─► │              │         │   │
│  │   │ • Survive    │    │ • Get gold   │    │ 1. Buy pots  │         │   │
│  │   │ • Get rich   │    │ • Raid dung. │    │ 2. Travel    │         │   │
│  │   │ • Get strong │    │ • Find gear  │    │ 3. Fight     │         │   │
│  │   │ • Socialize  │    │ • Make ally  │    │ 4. Return    │         │   │
│  │   └──────────────┘    └──────────────┘    └──────────────┘         │   │
│  │                                                  │                  │   │
│  └──────────────────────────────────────────────────┼──────────────────┘   │
│                                                     │                       │
│                                                     ▼                       │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                         BODY (Action Layer)                          │   │
│  │                                                                      │   │
│  │   ┌──────────────┐    ┌──────────────┐    ┌──────────────┐         │   │
│  │   │   COMBAT     │    │  NAVIGATION  │    │   SOCIAL     │         │   │
│  │   │              │    │              │    │              │         │   │
│  │   │ • Attack     │    │ • Pathfind   │    │ • Speak      │         │   │
│  │   │ • Defend     │    │ • Use gates  │    │ • Trade      │         │   │
│  │   │ • Flee       │    │ • Recall     │    │ • Emote      │         │   │
│  │   │ • Use items  │    │ • Follow     │    │ • Party      │         │   │
│  │   └──────────────┘    └──────────────┘    └──────────────┘         │   │
│  │                                                                      │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                        │
│                                    ▼                                        │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                      SENSES (Perception Layer)                       │   │
│  │                                                                      │   │
│  │  • Location & surroundings      • Nearby creatures & players        │   │
│  │  • Health, mana, stamina        • Inventory & equipment             │   │
│  │  • Combat state                 • Chat messages                     │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
│                                    │                                        │
└────────────────────────────────────┼────────────────────────────────────────┘
                                     │
                                     ▼
                          ┌─────────────────────┐
                          │     ServUO World    │
                          │                     │
                          │  Monsters, Items,   │
                          │  NPCs, Players,     │
                          │  Dungeons, Towns    │
                          └─────────────────────┘
```

---

## Layer 1: Soul (Identity)

The unchanging core of who the agent is.

```yaml
# Example: Aldric the Adventurer
soul:
  name: "Aldric"
  title: "the Bold"

  background: |
    Former guard of Trinsic who left after his captain was
    killed by orcs. Now seeks fortune and vengeance in equal
    measure. Dreams of owning a ship someday.

  personality:
    bravery: 0.8        # 0=cowardly, 1=reckless
    greed: 0.6          # 0=generous, 1=greedy
    sociability: 0.5    # 0=loner, 1=social butterfly
    aggression: 0.7     # 0=pacifist, 1=aggressive
    loyalty: 0.9        # 0=treacherous, 1=loyal

  skills:              # What they're good at
    combat: "swordsmanship, tactics"
    magic: "none"
    trade: "basic haggling"

  fears:
    - "liches (saw one kill his captain)"
    - "deep water (can't swim)"

  desires:
    - "enough gold to buy a ship"
    - "revenge on the orc chieftain"
    - "a trustworthy companion"
```

### How Soul Affects Behavior

| Trait | Low Value | High Value |
|-------|-----------|------------|
| Bravery | Flees early, avoids danger | Fights to the death, takes risks |
| Greed | Shares loot, helps freely | Hoards gold, charges for help |
| Sociability | Solo adventurer, terse | Seeks party, chatty |
| Aggression | Avoids fights, diplomatic | Attacks first, hostile |
| Loyalty | Abandons allies | Dies for friends |

---

## Layer 2: Mind (Decision Making)

### 2.1 Drives (Always Active)

Fundamental needs that generate goals:

```python
class Drives:
    """Fundamental needs that motivate the agent."""

    SURVIVAL = {
        "trigger": lambda state: state.health < 50 or state.food < 10,
        "generates": ["heal", "find_food", "flee_danger"],
        "priority": 100  # Highest
    }

    WEALTH = {
        "trigger": lambda state: state.gold < state.desired_gold,
        "generates": ["raid_dungeon", "trade", "take_job"],
        "priority": 60
    }

    POWER = {
        "trigger": lambda state: state.skills_below_target(),
        "generates": ["train_skills", "find_better_gear"],
        "priority": 50
    }

    SOCIAL = {
        "trigger": lambda state: state.loneliness > 0.5,
        "generates": ["visit_tavern", "find_companion", "chat"],
        "priority": 30
    }

    VENGEANCE = {
        "trigger": lambda state: state.has_grudge(),
        "generates": ["hunt_enemy"],
        "priority": 70  # High when active
    }

    REST = {
        "trigger": lambda state: state.fatigue > 0.8,
        "generates": ["find_inn", "make_camp"],
        "priority": 40
    }
```

### 2.2 Goals (Current Objectives)

Generated by drives, tracked until complete:

```python
@dataclass
class Goal:
    name: str
    description: str
    priority: int

    # Completion conditions
    success_conditions: List[Condition]
    failure_conditions: List[Condition]

    # Planning hints
    suggested_location: Optional[str]
    required_items: List[str]
    estimated_danger: float  # 0-1

    # State
    status: str  # "pending", "active", "completed", "failed"
    progress: float  # 0-1

    # Memory
    attempts: int
    last_attempt: datetime

# Example goals
RAID_DUNGEON = Goal(
    name="raid_dungeon",
    description="Clear monsters in {dungeon} and collect loot",
    priority=60,
    success_conditions=[
        Condition("inventory_value_increased", threshold=500),
        Condition("time_spent", min_minutes=30)
    ],
    failure_conditions=[
        Condition("death"),
        Condition("health_critical", threshold=10)
    ],
    suggested_location="dungeon_entrance",
    required_items=["weapon", "healing_potions:5"],
    estimated_danger=0.6
)
```

### 2.3 Planner (LLM + Rules Hybrid)

Converts goals into action sequences:

```python
class Planner:
    """Generates plans to achieve goals."""

    async def create_plan(self, goal: Goal, state: WorldState, soul: Soul) -> Plan:
        """
        Use LLM for complex planning, rules for common patterns.
        """

        # Check for common patterns first (fast, no LLM)
        if goal.name == "raid_dungeon":
            return self._plan_dungeon_raid(goal, state, soul)

        if goal.name == "sell_loot":
            return self._plan_sell_loot(state)

        # Complex or novel goals: use LLM
        return await self._llm_plan(goal, state, soul)

    def _plan_dungeon_raid(self, goal, state, soul) -> Plan:
        """Rule-based dungeon raid planning."""
        steps = []

        # 1. Check supplies
        if state.healing_potions < 5:
            steps.append(Task("buy_item", item="healing_potion", quantity=10))

        if state.weapon_durability < 30:
            steps.append(Task("repair_equipment"))

        # 2. Travel to dungeon
        dungeon = goal.params.get("dungeon", self._choose_dungeon(state, soul))
        steps.append(Task("travel", destination=dungeon.entrance))

        # 3. Dungeon crawl
        steps.append(Task("dungeon_crawl",
            dungeon=dungeon,
            retreat_health=30 if soul.personality.bravery < 0.5 else 15,
            loot_threshold=100  # Min value to pick up
        ))

        # 4. Return to town
        steps.append(Task("travel", destination="britain"))

        # 5. Sell and resupply
        steps.append(Task("sell_loot"))
        steps.append(Task("deposit_gold"))

        return Plan(steps=steps, goal=goal)

    async def _llm_plan(self, goal, state, soul) -> Plan:
        """LLM-generated plan for complex situations."""
        prompt = f"""
You are {soul.name}, {soul.background}

Current situation:
- Location: {state.location}
- Health: {state.health}/{state.max_health}
- Gold: {state.gold}
- Inventory: {state.inventory_summary}

Your goal: {goal.description}

Create a step-by-step plan. Available actions:
- travel <destination>
- buy_item <item> <quantity>
- sell_loot
- fight <target>
- flee
- rest
- talk <person>
- use_item <item>

Plan (one action per line):
"""
        response = await self.llm.generate(prompt)
        return self._parse_plan(response)
```

---

## Layer 3: Body (Action Execution)

### 3.1 Behavior Tree

Handles moment-to-moment decisions:

```
ROOT
├── SURVIVAL (highest priority)
│   ├── [health < 20%] → UseHealingPotion OR Flee
│   ├── [poisoned] → UseCurePotion OR SeekHealer
│   └── [starving] → Eat OR BuyFood
│
├── COMBAT (when in danger)
│   ├── [enemy_attacking]
│   │   ├── [can_win] → Fight
│   │   │   ├── [enemy_caster] → CloseDistance + Interrupt
│   │   │   ├── [enemy_melee] → Kite OR Melee
│   │   │   └── [multiple_enemies] → AOE OR FocusWeakest
│   │   └── [cannot_win] → Flee
│   │       ├── [has_recall] → RecallSpell
│   │       └── [no_recall] → RunToGuards
│   └── [enemy_nearby_passive]
│       ├── [aggressive_personality] → Attack
│       └── [cautious_personality] → Avoid
│
├── GOAL_PURSUIT (current plan)
│   ├── [has_active_plan] → ExecuteNextStep
│   └── [no_plan] → RequestPlan
│
├── SOCIAL (when addressed)
│   ├── [player_speaking] → LLM_Response
│   ├── [npc_speaking] → LLM_Response
│   └── [greeting_appropriate] → Greet
│
└── IDLE (nothing to do)
    ├── [at_tavern] → DrinkEmote OR TellStory
    ├── [at_shop] → BrowseWares
    └── [wilderness] → LookAround OR MakeComment
```

### 3.2 Combat System

```python
class CombatController:
    """Handles all combat decisions."""

    def __init__(self, soul: Soul):
        self.soul = soul
        self.flee_threshold = 0.3 - (soul.personality.bravery * 0.2)
        # Brave: flee at 10%, Coward: flee at 30%

    def evaluate_threat(self, enemies: List[Mobile], state: WorldState) -> ThreatLevel:
        """Assess if we can win this fight."""
        our_power = self._calculate_power(state)
        enemy_power = sum(self._calculate_power(e) for e in enemies)

        ratio = our_power / max(enemy_power, 1)

        if ratio > 2.0:
            return ThreatLevel.TRIVIAL
        elif ratio > 1.2:
            return ThreatLevel.EASY
        elif ratio > 0.8:
            return ThreatLevel.FAIR
        elif ratio > 0.5:
            return ThreatLevel.HARD
        else:
            return ThreatLevel.DEADLY

    def choose_action(self, enemies: List[Mobile], state: WorldState) -> CombatAction:
        """Decide what to do this combat tick."""

        # Check if we should flee
        if state.health_percent < self.flee_threshold:
            return CombatAction.FLEE

        threat = self.evaluate_threat(enemies, state)

        # Too dangerous?
        if threat == ThreatLevel.DEADLY and self.soul.personality.bravery < 0.9:
            return CombatAction.FLEE

        # Need healing?
        if state.health_percent < 0.5 and state.has_item("healing_potion"):
            return CombatAction.USE_POTION

        # Fight!
        target = self._select_target(enemies)
        return CombatAction.ATTACK(target)

    def _select_target(self, enemies: List[Mobile]) -> Mobile:
        """Pick who to attack."""
        # Priority: casters > low health > closest
        casters = [e for e in enemies if e.is_caster]
        if casters:
            return min(casters, key=lambda e: e.health)

        return min(enemies, key=lambda e: (e.health, e.distance))
```

### 3.3 Navigation System

```python
class Navigator:
    """Handles all movement and travel."""

    # Known locations and their coordinates
    LANDMARKS = {
        "britain": (1416, 1696),
        "britain_bank": (1438, 1690),
        "minoc": (2525, 587),
        "covetous_entrance": (2498, 916),
        "destard_entrance": (1176, 2637),
        # ... etc
    }

    # Travel routes (for long distances)
    ROUTES = {
        ("britain", "covetous"): ["britain", "minoc", "covetous_entrance"],
        ("britain", "destard"): ["britain", "trinsic", "destard_entrance"],
    }

    async def travel_to(self, destination: str, state: WorldState) -> bool:
        """Navigate to a destination."""

        # Already there?
        if self._at_location(destination, state):
            return True

        # Can we recall/gate?
        if state.can_cast("recall") and destination in self.RUNE_LOCATIONS:
            return await self._recall_to(destination)

        # Walk there
        route = self._find_route(state.location, destination)

        for waypoint in route:
            success = await self._walk_to(waypoint, state)
            if not success:
                return False

        return True

    async def _walk_to(self, target: Tuple[int, int], state: WorldState) -> bool:
        """Walk to nearby location using ServUO pathfinding."""
        # Send pathfind command to ServUO
        await self.servuo.pathfind(target)

        # Wait for arrival or timeout
        timeout = 60  # seconds
        start = time.time()

        while time.time() - start < timeout:
            if self._at_coords(target, state):
                return True

            # Check for interruptions
            if state.in_combat:
                return False  # Combat takes priority

            await asyncio.sleep(0.5)

        return False  # Timeout
```

---

## Layer 4: Senses (Perception)

### World State

Everything the agent knows about the world:

```python
@dataclass
class WorldState:
    """Complete snapshot of what the agent perceives."""

    # Self
    health: int
    max_health: int
    mana: int
    max_mana: int
    stamina: int

    # Location
    location: str
    coordinates: Tuple[int, int, int]
    region: str  # "britain", "dungeon_covetous_level2", etc.
    is_inside: bool

    # Surroundings
    nearby_mobiles: List[Mobile]  # Players, NPCs, monsters
    nearby_items: List[Item]
    nearby_corpses: List[Corpse]

    # Combat
    in_combat: bool
    current_target: Optional[Mobile]
    attacking_me: List[Mobile]

    # Inventory
    gold: int
    inventory: List[Item]
    equipped: Dict[str, Item]
    weight: int
    max_weight: int

    # Social
    recent_chat: List[ChatMessage]
    party_members: List[str]

    # Time
    game_time: str  # "morning", "evening", etc.

    # Computed properties
    @property
    def health_percent(self) -> float:
        return self.health / max(self.max_health, 1)

    @property
    def enemies_nearby(self) -> List[Mobile]:
        return [m for m in self.nearby_mobiles if m.is_hostile]

    @property
    def players_nearby(self) -> List[Mobile]:
        return [m for m in self.nearby_mobiles if m.is_player]
```

---

## Layer 5: Memory System

Based on Stanford Generative Agents:

```python
class Memory:
    """Long-term memory with retrieval and reflection."""

    def __init__(self, soul: Soul):
        self.soul = soul
        self.observations: List[Observation] = []
        self.reflections: List[Reflection] = []
        self.relationships: Dict[str, Relationship] = {}

    def observe(self, event: str, importance: int = 5):
        """Record something that happened."""
        self.observations.append(Observation(
            timestamp=datetime.now(),
            description=event,
            importance=importance,
            location=self.current_location
        ))

    async def reflect(self, llm: OllamaClient):
        """
        Periodically synthesize observations into insights.
        Called every ~30 minutes of game time.
        """
        recent = self._get_recent_observations(hours=2)

        prompt = f"""
You are {self.soul.name}. Review your recent experiences and
form 1-2 insights about what happened.

Recent events:
{self._format_observations(recent)}

What patterns do you notice? What did you learn?
Format: "I learned that..." or "I noticed that..."
"""

        insights = await llm.generate(prompt)

        for insight in self._parse_insights(insights):
            self.reflections.append(Reflection(
                timestamp=datetime.now(),
                insight=insight,
                source_observations=recent
            ))

    def update_relationship(self, name: str, event: str, delta: int):
        """Update how we feel about someone."""
        if name not in self.relationships:
            self.relationships[name] = Relationship(name=name)

        rel = self.relationships[name]
        rel.sentiment = max(-100, min(100, rel.sentiment + delta))
        rel.interactions.append(event)

    def recall(self, query: str, k: int = 5) -> List[str]:
        """Retrieve relevant memories for a situation."""
        # Combine observations and reflections
        all_memories = self.observations + self.reflections

        # Score by recency + importance + relevance
        scored = []
        for mem in all_memories:
            score = self._score_memory(mem, query)
            scored.append((score, mem))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [mem.description for _, mem in scored[:k]]


# Memory examples:
"""
OBSERVATIONS:
- "Fought three harpies in Covetous, took heavy damage"
- "Met a player named 'Shadowblade' who helped me escape"
- "Found a silver sword worth 2000 gold"
- "Elena at the tavern mentioned orc activity near Minoc"

REFLECTIONS:
- "I notice that Covetous level 2 is dangerous alone - I should find a partner"
- "Shadowblade seems trustworthy - they could have let me die but didn't"
- "The silver sword is my best weapon now, I should protect it"

RELATIONSHIPS:
- Shadowblade: +40 (helped in combat)
- Orcs: -80 (killed my captain)
- Elena: +20 (friendly, good information)
"""
```

---

## Integration with ServUO

### Option 1: Full Python Control (via ClassicAssist)

```
ClassicAssist ◄──► Python Coordinator ◄──► LLM
     │
     ▼
  ServUO (just world simulation)
```

### Option 2: ServUO Plugin + Python Brain (Recommended)

```csharp
// ServUO C# plugin: AgentBridge.cs

public class AgentBridge : Timer
{
    private static HttpClient _client = new HttpClient();
    private const string COORDINATOR_URL = "http://localhost:9999";

    public static void Initialize()
    {
        // Hook into speech events
        EventSink.Speech += OnSpeech;

        // Start tick timer for agents
        new AgentBridge().Start();
    }

    private static void OnSpeech(SpeechEventArgs e)
    {
        // Check if speech is directed at an agent NPC
        var nearbyAgents = GetAgentsNear(e.Mobile, 10);

        foreach (var agent in nearbyAgents)
        {
            // Forward to Python coordinator
            var response = await _client.PostAsync(
                $"{COORDINATOR_URL}/speech",
                new {
                    agent = agent.Name,
                    speaker = e.Mobile.Name,
                    text = e.Speech,
                    location = agent.Location
                }
            );

            // Agent responds
            var reply = await response.Content.ReadAsStringAsync();
            agent.Say(reply);
        }
    }

    protected override void OnTick()
    {
        // Every 5 seconds, update agent states
        foreach (var agent in AgentRegistry.All)
        {
            var state = CollectWorldState(agent);
            var action = await GetAgentAction(agent, state);
            ExecuteAction(agent, action);
        }
    }
}
```

---

## Example: A Day in the Life of Aldric

```
06:00 - MORNING
  [Drive: REST satisfied, WEALTH activates]
  [Goal generated: RAID_DUNGEON(Covetous)]
  [Plan: buy_potions → travel → raid → return → sell]

  Aldric wakes at the Britain Inn
  Aldric: *stretches* "Time to earn some gold"

07:00 - PREPARATION
  [Task: buy_potions]
  Travels to reagent shop
  Buys 10 healing potions, 5 cure potions

  Aldric: "This should keep me alive"

08:00 - TRAVEL
  [Task: travel(Covetous)]
  Walks Britain → Minoc road

  [EVENT: Player approaches]
  Player: "Hail! Where are you headed?"

  [LLM generates contextual response]
  Aldric: "Covetous. Heard there's good loot on level 2.
           Watch yourself if you go - harpies are thick."

  [Memory: Met player on road to Covetous]

10:00 - DUNGEON
  [Task: dungeon_crawl(Covetous)]
  Enters dungeon, begins fighting

  [Combat: 3 harpies]
  - Evaluates threat: FAIR
  - Engages, uses potion at 40% health
  - Wins, loots corpses

  [Memory: "Fought harpies, found 340 gold"]

  [Combat: Lich Lord]
  - Evaluates threat: DEADLY
  - [Soul.fears contains "liches"]
  - [Bravery 0.8 but fear override]

  Aldric: "No... not again!" *flees*

  [Memory: "Encountered lich, had to flee" importance=8]

12:00 - RETREAT
  [Health critical, plan interrupted]
  [New goal: SURVIVAL]
  Uses last potion, recalls to Britain

  Aldric: *panting* "Too close..."

13:00 - RECOVERY
  [Drive: SURVIVAL → heal]
  Visits healer, rests at inn

  [Drive: SOCIAL activates]
  Goes to tavern

14:00 - TAVERN
  [At tavern, sees Elena and Throk]

  Elena: "Aldric! You look like death warmed over!"

  Aldric: "Nearly was. Lich in Covetous. Third level."

  Throk: "Lich? Bah. I've killed dozens."

  Aldric: "Then come with me tomorrow. We split the loot."

  [Memory: "Proposed dungeon partnership with Throk"]
  [Relationship: Throk +5 (potential ally)]

  [REFLECTION triggered]
  [Insight: "Covetous level 3 is too dangerous alone.
             I should find a partner for deep dungeons."]

18:00 - EVENING
  [Drive: REST activates]
  Returns to inn

  Aldric: "Tomorrow. With Throk, that lich dies."

  [Goal queued: RAID_DUNGEON(Covetous, partner=Throk)]
```

---

## File Structure

```
uo_agents/
├── coordinator/
│   ├── main.py                 # Entry point
│   │
│   ├── soul/
│   │   ├── soul.py            # Identity, personality
│   │   └── templates/         # Predefined character types
│   │       ├── adventurer.yaml
│   │       ├── merchant.yaml
│   │       └── mage.yaml
│   │
│   ├── mind/
│   │   ├── drives.py          # Fundamental motivations
│   │   ├── goals.py           # Goal generation & tracking
│   │   └── planner.py         # Plan generation (LLM + rules)
│   │
│   ├── body/
│   │   ├── behavior_tree.py   # Moment-to-moment decisions
│   │   ├── combat.py          # Combat controller
│   │   ├── navigation.py      # Movement & pathfinding
│   │   └── social.py          # Conversation handling
│   │
│   ├── senses/
│   │   ├── perception.py      # World state collection
│   │   └── world_state.py     # State data structures
│   │
│   ├── memory/
│   │   ├── memory.py          # Observation & recall
│   │   ├── reflection.py      # Memory synthesis
│   │   └── relationships.py   # Social tracking
│   │
│   └── llm/
│       ├── client.py          # Ollama interface
│       └── prompts.py         # Prompt templates
│
├── servuo_plugin/             # C# ServUO integration
│   ├── AgentBridge.cs
│   └── AgentNPC.cs
│
├── config/
│   ├── world.yaml             # Locations, routes, landmarks
│   └── agents/                # Individual agent configs
│       ├── aldric.yaml
│       ├── mira.yaml
│       └── throk.yaml
│
└── docs/
    └── AUTONOMOUS_ADVENTURER_ARCHITECTURE.md  # This file
```

---

## Implementation Priority

| Phase | Component | Effort | Impact |
|-------|-----------|--------|--------|
| 1 | Basic drives + goals | 1 day | Agents have purpose |
| 2 | Rule-based planner | 1 day | Agents execute plans |
| 3 | Combat controller | 1 day | Agents fight intelligently |
| 4 | Navigation system | 1 day | Agents travel the world |
| 5 | Memory + reflection | 2 days | Agents remember & learn |
| 6 | ServUO integration | 2 days | Runs in actual game |
| 7 | Multi-agent social | 2 days | Agents interact with each other |

**Total: ~10 days to full autonomous adventurers**

---

## The Dream

Imagine logging into your private UO server and seeing:

- Aldric and Throk fighting through Covetous together
- Mira in the mage shop, researching ancient texts
- Elena serving drinks, gossiping about what Aldric found
- A new adventurer arriving in Britain, asking for directions
- Two agents arguing about who gets the magic sword they found
- An agent warning you: "Don't go to Destard - saw a dragon"

All emergent. All driven by their goals, personalities, and memories.

**This is possible. Let's build it.**
