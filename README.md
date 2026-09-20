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

## Which model, and why

The default is **qwen3:4b** on Ollama, with `llm.prompt_mode: chatml_prefill`. This
section is the reasoning, with the numbers it was based on, so the choice can be
revisited when something better comes along.

### What the workload actually needs

Every LLM call here wants **one short line**: a verb (`WAIT` / `SAY` / `MOVE`), a
sentence of dialogue, or a goal. Prompts are ~300 tokens, mostly static (persona,
goals, rules) with a small per-tick tail (memories, situation). The box is a CPU
(no GPU offload), so:

- **Prefill dominates**, not generation. Ollama caches the KV state of a prompt's
  prefix; with the static text first and the per-tick text last, only ~50 tokens
  are evaluated per call instead of ~300. Anything that breaks that cache costs
  more than the model's raw speed does.
- **Generation throughput is shared.** Four simultaneous calls don't go faster in
  parallel, they each go four times slower. Short outputs matter more than a fast
  model.
- **Judgment matters more than eloquence.** The failure that actually hurts is an
  NPC standing silently next to a player, or walking away from one.

### What was compared

All measured on the real prompts, same machine, same tick harness, models pulled
from the Ollama library (Sep 2026).

| | qwen2.5:3b | phi4-mini (3.8B) | qwen3:4b | qwen3.5:4b |
|---|---|---|---|---|
| decision call, steady state | 1.13s | 0.97s | 0.76s | ~5.5s |
| player standing next to NPC, x8 | WAIT 8 | SAY 4, MOVE 4 | **SAY 8** | SAY 8 |
| alone, x4 | WAIT 4 | MOVE 4 → SAY 3 with a rule | WAIT 3, MOVE 1 | — |
| prefix cache | native | native | native, `-np 4` | **no** (see below) |
| thinking mode | no | no | yes, disabled via prefill | yes, forced `-np 1` |
| dialogue | good | generic | best | good |

**qwen2.5:3b** (the previous default) is fast and never wrong-footed, because it
never does anything: WAIT to everyone, every time, even with a rule telling it to
greet. Safe, passive, dull.

**phi4-mini** is a drop-in and lively, but erratic: it walked away from a player
who had just approached half the time, and when told not to, it started greeting
empty rooms — and once emitted `"SHOOT."` as its entire action.

**qwen3:4b** got the judgment right consistently — 24/24 greetings across three
separate runs, quiet when alone — and writes the best lines (*"Bring it here. I'll
mend it by sundown if it's worth mending."*). It costs integration work, described
below, which is why it was not a drop-in.

**qwen3.5:4b** (and qwen3.8, lfm2, gemma3) were ruled out by architecture, not
quality. See the next section.

### Why the prompt mode exists

qwen3 is a thinking model. With the cue (`ACTION:`) at the end of the user message,
Ollama's renderer starts a fresh assistant turn and the model narrates its
reasoning as the answer — 8/8 unusable. With the cue *opening* the assistant turn
after an empty `<think></think>` block, it emits the verb. So in `chatml_prefill`
mode the client renders ChatML itself (`raw: true`) and prefills the cue.

A second habit follows from that: after `ACTION:` it writes the verb, a blank line,
then prose — never `SAY | text`. So decisions are **verb-first**: a 4-token call
(a WAIT costs ~0.1s), then a spoken line only for SAY, a destination only for MOVE.
Every one of those calls extends one static prefix, so the cache holds across them
(probe: 250/311 tokens cached on a decision made right after a line call).

Two things learned the hard way, both now structural:

- **Spoken-line prompts carry no memories.** `said()` records each line, and under
  a `Cedric says: "` prefill the model copied its own last line, tick after tick,
  whatever was asked.
- **No quoted examples in prefill mode.** An open-quote prefill facing quoted
  examples copies example #1; the format examples also leaked verbatim into
  speech (a tavern keeper offering "fine steel").

`prompt_mode: ollama` reproduces the pre-existing prompts byte for byte, so
switching back to qwen2.5 is a three-line config change with no code path change.

### Hybrid / recurrent models and the prefix cache

qwen3.5 looked like the obvious upgrade (newer, small, MLX builds for the Mac
mini). It runs ~5–10x slower per call here, and the reason is worth recording
because it applies to any hybrid or recurrent model (qwen3.5, lfm2, granite4,
and sliding-window models like gemma3):

Recurrent layers keep a running compressed state, not per-token KV. That state
cannot be rewound to token 324 from token 344 — llama.cpp can only resume from a
saved **checkpoint**, and it saves one at the *end* of each prompt. Exact repeat
hits; one changed digit in the tail misses and re-prefills everything. The log
line is `forcing full prompt re-processing due to lack of cache data (likely due
to SWA or hybrid/recurrent memory)`.

There is a workaround, verified but not adopted: one warm request per NPC per
prompt type, `raw: true`, ending exactly at the static/dynamic boundary, creates a
checkpoint there; llama.cpp then maintains it and the host prompt cache preserves
it across NPCs even with one slot. It brought qwen3.5 from ~5.5s to ~1.1s per call,
still ~2x qwen3:4b, and Ollama forces `-np 1` for that architecture. Not worth it
on this CPU; possibly worth it on the mini's MLX engine.

### Ollama server settings that matter

- **`OLLAMA_NUM_PARALLEL=4`** (systemd drop-in). One slot means NPCs evict each
  other's cached prefix; with four, each NPC's prefix stays resident. Ollama
  ignores this for architectures it can't parallelise (qwen3.5).
- **Keep Ollama current.** 0.15.6 → 0.34.2 doubled CPU prefill (102 → 228 tok/s)
  and added `prompt_eval_cached_count` to the API, which is how the cache claims
  above were verified rather than inferred.
- `keep_alive: -1` is sent on every request; the default unload after five idle
  minutes cost a ~5.7s cold start.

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
