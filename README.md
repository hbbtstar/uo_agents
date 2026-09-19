# UO Agents — Autonomous NPCs & Adventurer Bots for Ultima Online

AI-driven agents for [Ultima Online](https://uo.com/) that perceive the game world, make decisions, and act autonomously. NPCs chat and wander with personality. PC (Player Character) agents fight monsters, loot corpses, craft items, trade, and socialize — all configured via YAML archetype files.

Built on a **Soul/Mind/Body/Senses** architecture inspired by the [Stanford Generative Agents](https://arxiv.org/abs/2304.03442) paper, with rule-based combat (no LLM latency in fights) and LLM-powered social interaction.

## Architecture

```
coordinator/
  agents/base.py        # Agent dataclass — memory, perception, thinking
  senses/world_state.py # WorldState, Mobile, CombatState, InventorySnapshot
  body/
    combat.py           # Rule-based combat (personality-driven flee/heal)
    navigation.py       # Named-location travel + pathfinding
    looting.py          # Corpse/item looting with greed-based radius
    crafting.py         # Gathering + crafting sessions (mining, smithing)
    trading.py          # Buy/sell at NPC vendors
  mind/
    drives.py           # Drive evaluator (survival, wealth, power, social, exploration)
    goals.py            # Goal manager with drive-based prioritization
    planner.py          # Rule-based plans (grind loops, travel, rest)
    llm_planner.py      # Periodic LLM strategic re-evaluation (~60s)
    npc_gate.py         # Rule-based throttle: which NPC ticks get an LLM call
  actions/executor.py   # LLM output → game commands
  actions/typesafe_parser.py  # Optional typed action parsing (off by default)
  llm/client.py         # Ollama HTTP client
  main.py               # Coordinator — TCP server, tick loop, PC/NPC branching
scripts/
  agent_bridge.py       # ClassicAssist macro — bridges game ↔ coordinator
config/
  archetypes/           # PC agent YAML configs
    warrior.yaml        # Aldric — brave melee fighter, flee@15%
    crafter.yaml        # Brunhild — miner/smith, wealth-focused, flee@40%
    explorer.yaml       # Finn — cartographer, exploration-focused, flee@30%
    socializer.yaml     # Rosalind — bard/gossip, tavern-lover, flee@50%
config.yaml             # NPC agents, locations, LLM settings
```

### How It Works

**NPCs** (blacksmith, tavern keeper, etc.) use a simple loop: gate → perceive → LLM thinks → act (SAY/MOVE/WAIT/EMOTE). The gate (`mind/npc_gate.py`) only spends an LLM call when someone spoke, a player arrived or is lingering, or an idle interval has passed; every other tick is a free WAIT. Tunable under `npc:` in `config.yaml`. With `llm.prompt_mode: chatml_prefill` (the qwen3 default) a decision is verb-first: a 4-token call answers WAIT/SAY/MOVE, and only SAY pays for a spoken line, only MOVE for a destination.

**PC agents** use a priority chain — no LLM in the combat loop:

1. **Combat** (rule-based) — attack, heal, flee based on personality traits
2. **Loot** — grab nearby corpses/items
3. **Social** (LLM) — respond to chat from players
4. **Crafting/Trading** — gather materials, craft items, buy supplies
5. **Goal pursuit** (planner) — grind loops, travel, rest
6. **LLM re-evaluation** (~60s) — strategic goal generation
7. **Idle** — wait

Combat decisions are 100% deterministic given the same world state and personality. A warrior with `bravery: 0.8` flees at 15% health; a socializer with `bravery: 0.2` flees at 50%.

## Quick Start

### Prerequisites

- Python 3.10+
- [Ollama](https://ollama.com/) for LLM inference
- [ClassicUO](https://www.classicuo.eu/) + [ClassicAssist](https://github.com/Reetus/ClassicAssist) for the game bridge
- A [ServUO](https://www.servuo.com/) server (or any UO shard)

### Setup

```bash
# Clone
git clone https://github.com/hbbtstar/uo_agents.git
cd uo_agents

# Virtual environment
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Pull an LLM model
ollama pull qwen3:4b            # default; see llm.prompt_mode in config.yaml
# ollama pull qwen2.5:3b-instruct  # passive-but-safe fallback (prompt_mode: ollama)

# Run tests (no game connection needed)
python test_standalone.py
python test_world_state.py
python test_combat.py
python test_navigation.py
python test_archetypes.py
```

### Run the Coordinator

```bash
# Test mode (simulated game states)
python coordinator/main.py --test

# Live mode (listens on port 9999 for bridge connections)
python coordinator/main.py
```

### Connect a Bridge

1. Open ClassicAssist in ClassicUO
2. Create a new Python macro
3. Paste the contents of `scripts/agent_bridge.py`
4. Edit `AGENT_NAME` to match a configured agent
5. Run the macro

## Adding a PC Agent

Create a YAML file in `config/archetypes/`:

```yaml
name: "YourAgent"
agent_type: "pc"
archetype: "warrior"

personality: |
  You are YourAgent, a bold warrior...

personality_traits:
  bravery: 0.8      # 0=coward, 1=fearless
  greed: 0.6        # 0=generous, 1=greedy
  sociability: 0.4   # 0=loner, 1=social butterfly
  aggression: 0.7    # 0=passive, 1=attacks on sight
  loyalty: 0.7       # 0=treacherous, 1=loyal

drive_weights:
  survival: 1.0
  wealth: 0.7
  power: 0.8
  social: 0.3
  exploration: 0.5

combat:
  style: "melee"
  flee_health_pct: 0.15

goals:
  - "Grow stronger through combat"
  - "Accumulate gold from monster loot"

home_location: "britain_bank"
```

The coordinator auto-loads all `config/archetypes/*.yaml` on startup.

## Tests

```
test_standalone.py   — NPC + PC agent behavior (mock LLM)
test_world_state.py  — WorldState parsing, edge cases
test_combat.py       — Combat decisions, personality effects
test_navigation.py   — Navigator, LootController, Planner, grind loop
test_archetypes.py   — Archetype loading, drive differences, crafting/trading
test_action_parsing.py — Regex parse characterization + TypeSafe path (stubbed)
test_npc_gate.py     — NPC think gating triggers and call reduction
test_prompt_modes.py — ollama vs chatml_prefill rendering, two-step decisions (mocked)
```

## Model and prompt mode

The default is **qwen3:4b** with `llm.prompt_mode: chatml_prefill`. Measured against
qwen2.5:3b and phi4-mini on the real prompts: same speed class on CPU, native prefix
caching, and it greets a player standing next to it 24/24 times where qwen2.5 answered
WAIT 8/8 and phi4-mini walked away half the time.

qwen3 needs the prefill mode: with the cue (`ACTION:`) at the end of the user message it
narrates its reasoning as the answer; with the cue opening the assistant turn after an
empty think block it emits the verb. The client renders ChatML itself (`raw: true`) and
every call an NPC makes extends one static prefix (persona, goals, rules), so the
expensive part stays cached across verb, line and reply calls. Spoken lines carry no
memories on purpose: with them in context the model copied its own previous line.

To go back to the passive-but-safe baseline, set `fast_model`/`smart_model` to
`qwen2.5:3b-instruct` and `prompt_mode: ollama`; the ollama-mode prompts are unchanged.

Hybrid/recurrent models (qwen3.5, lfm2) do not prefix-cache on llama.cpp without a
checkpoint at the static/dynamic boundary; see the session notes in git history before
trying one.

## Optional: TypeSafe action parsing

Small models are inconsistent about output format. When one replies
`SAY | Aye, fine steel here` the regex parser in `actions/executor.py` handles
it exactly. When it replies `Aye, fine steel here` with no prefix, or
`I shall head to the market`, the parser falls back to keyword guessing against
a hardcoded word list — which, among other things, routes every destination
phrased with an article to the tavern.

Setting `typesafe.enabled` in `config.yaml` replaces that guessing step with a
typed judgment: one request asks which action the text expresses and which of
the known locations it names, choosing from a closed set built from your
`locations` config. Well-formed output short-circuits before any network call,
so this only costs a request on the ticks that were already guessing.

```bash
pip install typesafe-sdk
export TYPESAFE_API_KEY=...      # read from the environment, not config.yaml
```

```yaml
typesafe:
  enabled: true
```

**This is off by default and the stack stays fully local without it.** Turning
it on sends the model's action text to a hosted API. Every failure mode — no
key, no SDK, API error, timeout, low confidence — falls back to the existing
regex path, so the tick loop never breaks on it.

## License

This project is provided as-is for educational and hobby purposes.
