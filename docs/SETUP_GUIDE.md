# UO Agents Setup Guide

Getting from zero to "Cedric is alive in Britain" in one session.

## Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        Your Machine                              │
│                                                                  │
│  ┌──────────┐     ┌──────────────┐     ┌───────────────────┐   │
│  │  ServUO  │◄────│  ClassicUO   │◄────│  Python Coordinator│   │
│  │ (Server) │     │  + Assistant │     │  (Agent Brain)     │   │
│  │ Port 2593│     │  (Client)    │     │  Port 9999         │   │
│  └──────────┘     └──────────────┘     └───────────────────┘   │
│                          │                      │               │
│                          │    TCP Socket        │               │
│                          └──────────────────────┘               │
│                                                                  │
│  ┌──────────┐                                                   │
│  │  Ollama  │  (LLM inference)                                  │
│  │ Port 11434                                                   │
│  └──────────┘                                                   │
└─────────────────────────────────────────────────────────────────┘
```

## Prerequisites

- **OS**: Windows (for ClassicUO), or Linux with Wine
- **RAM**: 8GB minimum (ServUO + Ollama + Client)
- **Disk**: ~5GB for UO client files + models

---

## Part 1: Ollama (LLM Server)

### 1.1 Install Ollama

```bash
# Linux
curl -fsSL https://ollama.com/install.sh | sh

# macOS
brew install ollama

# Windows
# Download from https://ollama.com/download
```

### 1.2 Pull the Model

```bash
# The 3B model - good balance of speed and quality
ollama pull qwen2.5:3b-instruct

# Verify it works
ollama run qwen2.5:3b-instruct "Say hello in 5 words"
```

### 1.3 Start Ollama Server

```bash
# Usually starts automatically, but if not:
ollama serve
```

Verify: `curl http://localhost:11434/api/tags` should return model list.

---

## Part 2: ServUO (Game Server)

### 2.1 Get ServUO

```bash
# Clone the repository
git clone https://github.com/ServUO/ServUO.git
cd ServUO
```

### 2.2 Build ServUO

**Windows:**
- Install Visual Studio 2022 (Community is fine)
- Open `ServUO.sln`
- Build → Build Solution (or just run, it builds automatically)

**Linux:**
```bash
# Install .NET SDK 8.0
# Ubuntu/Debian:
wget https://packages.microsoft.com/config/ubuntu/22.04/packages-microsoft-prod.deb
sudo dpkg -i packages-microsoft-prod.deb
sudo apt update
sudo apt install dotnet-sdk-8.0

# Build
dotnet build ServUO.sln
```

### 2.3 Get UO Client Files

ServUO needs original Ultima Online client files. Options:

1. **From existing UO install** - Copy from `C:\Program Files\EA Games\Ultima Online Classic`
2. **UO Forever files** - Search for "Ultima Online classic client files"
3. **Archive.org** - Has classic client packages

You need these files in a folder:
```
art.mul, artidx.mul, anim.mul, animidx.mul,
cliloc.enu, fonts.mul, gumpart.mul, gumpidx.mul,
hues.mul, light.mul, lightidx.mul, map0.mul,
multi.mul, multiidx.mul, palette.mul, radarcol.mul,
skills.mul, sound.mul, soundidx.mul, speech.mul,
staidx0.mul, statics0.mul, texidx.mul, texmaps.mul,
tiledata.mul, unifont*.mul
```

### 2.4 Configure ServUO

Edit `ServUO/Config/Server.cfg`:
```
# Set data path to your UO client files
set DataPath "C:\UO\Client"

# Or on Linux
set DataPath "/home/user/uo-client"
```

### 2.5 First Run

```bash
# Windows
dotnet run --project ServUO.csproj

# Or double-click ServUO.exe after building
```

First run creates admin account. Remember these credentials!

The server runs on port **2593** by default.

---

## Part 3: ClassicUO + ClassicAssist

### 3.1 Get ClassicUO

Download from: https://github.com/ClassicUO/ClassicUO/releases

Extract to a folder like `C:\ClassicUO`

### 3.2 Get ClassicAssist

Download from: https://github.com/Reetus/ClassicAssist/releases

Extract to the same folder as ClassicUO.

### 3.3 Configure ClassicUO

Create/edit `settings.json` in the ClassicUO folder:

```json
{
  "ip": "127.0.0.1",
  "port": 2593,
  "ultimaonlinedirectory": "C:\\UO\\Client",
  "clientversion": "7.0.15.1",
  "plugins": [
    "ClassicAssist.dll"
  ]
}
```

### 3.4 First Launch

1. Run `ClassicUO.exe`
2. Should connect to your local ServUO
3. Create a character (or use admin account)
4. Verify ClassicAssist loaded (should see "CA" icon or menu)

---

## Part 4: Create the Agent Character

### 4.1 In-Game Character Creation

1. Launch ClassicUO, connect to ServUO
2. Create a new character named **"Cedric"**
3. Customize appearance (blacksmith-appropriate)
4. Enter the world

### 4.2 Position Cedric

Use GM commands (if admin) or walk to Britain Forge:

```
[go 1416 1696 0
```

This places Cedric at the forge location from our config.

### 4.3 Note the Serial

Every game object has a serial number. We'll need Cedric's for the bridge.

In ClassicAssist, open Object Inspector and click on your character to get the serial.

---

## Part 5: The Agent Bridge Script

### 5.1 Create the Macro

In ClassicAssist:
1. Go to Macros tab
2. Create new macro called "AgentBridge"
3. Set to Python scripting mode

### 5.2 The Bridge Script

Create this as your macro script:

```python
"""
Agent Bridge for ClassicAssist
Connects the game client to the Python coordinator.
"""

import socket
import json
import time
from ClassicAssist.UO.Data import Statics
from ClassicAssist.UO.Objects import Mobile, Item
from ClassicAssist.UO import World, Player
from Assistant import Engine

# Configuration
COORDINATOR_HOST = "127.0.0.1"
COORDINATOR_PORT = 9999
AGENT_NAME = "Cedric"
TICK_INTERVAL = 2.0  # seconds between updates

class AgentBridge:
    def __init__(self):
        self.socket = None
        self.last_chat = []
        self.chat_history = []

    def connect(self):
        """Connect to the coordinator."""
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((COORDINATOR_HOST, COORDINATOR_PORT))
            self.socket.settimeout(5.0)

            # Register
            self.send({"type": "register", "agent_name": AGENT_NAME})
            response = self.receive()

            if response.get("status") == "ok":
                SysMessage(f"[Agent] Connected as {AGENT_NAME}")
                return True
            else:
                SysMessage(f"[Agent] Registration failed: {response}")
                return False

        except Exception as e:
            SysMessage(f"[Agent] Connection failed: {e}")
            return False

    def send(self, data):
        """Send JSON to coordinator."""
        msg = json.dumps(data).encode('utf-8')
        self.socket.sendall(msg)

    def receive(self):
        """Receive JSON from coordinator."""
        data = self.socket.recv(8192)
        if data:
            return json.loads(data.decode('utf-8'))
        return {}

    def get_game_state(self):
        """Gather current game state."""
        state = {
            "location": self.get_location_name(),
            "position": {
                "x": Player.X,
                "y": Player.Y,
                "z": Player.Z
            },
            "health": Player.Hits,
            "max_health": Player.HitsMax,
            "mana": Player.Mana,
            "stamina": Player.Stamina,
            "nearby_players": self.get_nearby_players(),
            "nearby_mobiles": self.get_nearby_mobiles(),
            "nearby_items": self.get_nearby_items(),
            "recent_chat": self.get_recent_chat()
        }
        return state

    def get_location_name(self):
        """Get descriptive location name."""
        x, y = Player.X, Player.Y

        # Check known locations (from config)
        locations = {
            "Britain Forge": (1416, 1696, 20),
            "Britain Bank": (1438, 1690, 20),
            "The Salty Dog Tavern": (1420, 1710, 20),
            "Britain Market": (1400, 1700, 20),
        }

        for name, (lx, ly, radius) in locations.items():
            if abs(x - lx) < radius and abs(y - ly) < radius:
                return name

        return f"Britain ({x}, {y})"

    def get_nearby_players(self):
        """Get list of nearby player characters."""
        players = []
        for mobile in World.Mobiles:
            if mobile.Serial != Player.Serial:
                # Check if it's a player (not NPC)
                if not mobile.Notoriety == 0x01:  # Innocent = player
                    continue

                dist = self.distance_to(mobile.X, mobile.Y)
                if dist < 15:
                    players.append({
                        "name": mobile.Name or "Unknown",
                        "serial": mobile.Serial,
                        "distance": dist,
                        "direction": self.direction_to(mobile.X, mobile.Y)
                    })
        return players

    def get_nearby_mobiles(self):
        """Get nearby NPCs and monsters."""
        mobiles = []
        for mobile in World.Mobiles:
            if mobile.Serial == Player.Serial:
                continue

            dist = self.distance_to(mobile.X, mobile.Y)
            if dist < 15:
                mobiles.append({
                    "name": mobile.Name or "Unknown",
                    "serial": mobile.Serial,
                    "distance": dist,
                    "notoriety": mobile.Notoriety
                })
        return mobiles

    def get_nearby_items(self):
        """Get interesting nearby items."""
        items = []
        for item in World.Items:
            dist = self.distance_to(item.X, item.Y)
            if dist < 5:
                items.append({
                    "name": item.Name or "item",
                    "serial": item.Serial
                })
        return items[:10]  # Limit to 10

    def get_recent_chat(self):
        """Get chat messages since last tick."""
        # ClassicAssist journal access
        recent = []
        # Note: Actual implementation depends on CA version
        # This is a simplified version
        return self.last_chat

    def distance_to(self, x, y):
        """Calculate distance to a point."""
        dx = abs(Player.X - x)
        dy = abs(Player.Y - y)
        return max(dx, dy)

    def direction_to(self, x, y):
        """Get cardinal direction to a point."""
        dx = x - Player.X
        dy = y - Player.Y

        if abs(dx) > abs(dy):
            return "east" if dx > 0 else "west"
        else:
            return "south" if dy > 0 else "north"

    def execute_command(self, command):
        """Execute a command from the coordinator."""
        cmd_type = command.get("type")

        if cmd_type == "say":
            text = command.get("text", "")
            Msg(text)
            SysMessage(f"[Agent] Said: {text}")

        elif cmd_type == "emote":
            text = command.get("text", "")
            # UO emote command
            Msg(f"*{text}*")

        elif cmd_type == "move":
            x = command.get("x")
            y = command.get("y")
            z = command.get("z", 0)
            # Pathfind to location
            Pathfind(x, y, z)
            SysMessage(f"[Agent] Moving to ({x}, {y})")

        elif cmd_type == "wait":
            # Do nothing, just wait
            pass

        elif cmd_type == "use":
            target = command.get("target")
            # Would need to resolve target name to serial
            SysMessage(f"[Agent] Would use: {target}")

        elif cmd_type == "attack":
            target = command.get("target")
            SysMessage(f"[Agent] Would attack: {target}")

    def tick(self):
        """Main tick - send state, get command, execute."""
        try:
            # Gather and send state
            state = self.get_game_state()
            self.send({
                "type": "tick",
                "agent_name": AGENT_NAME,
                "state": state
            })

            # Get response
            response = self.receive()

            # Execute any command
            if "command" in response:
                self.execute_command(response["command"])

            return True

        except socket.timeout:
            SysMessage("[Agent] Tick timeout")
            return True
        except Exception as e:
            SysMessage(f"[Agent] Tick error: {e}")
            return False

    def run(self):
        """Main loop."""
        if not self.connect():
            return

        SysMessage("[Agent] Starting main loop...")

        while not Stop():
            if not self.tick():
                break
            Pause(int(TICK_INTERVAL * 1000))

        if self.socket:
            self.socket.close()
        SysMessage("[Agent] Stopped.")


# Chat capture hook
def on_speech(sender, args):
    """Capture incoming speech."""
    if args.Mobile and args.Mobile.Serial != Player.Serial:
        bridge.last_chat.append({
            "speaker": args.Mobile.Name or "Someone",
            "text": args.Speech
        })
        # Keep only recent
        bridge.last_chat = bridge.last_chat[-5:]

# Create and run bridge
bridge = AgentBridge()

# Hook into speech events (CA-specific)
# Engine.PacketHandler.OnASCIISpeech += on_speech
# Engine.PacketHandler.OnUnicodeSpeech += on_speech

bridge.run()
```

### 5.3 Simplified Test Version

If the full bridge has issues, use this minimal test:

```python
"""Minimal bridge test."""
import socket
import json

COORDINATOR_HOST = "127.0.0.1"
COORDINATOR_PORT = 9999

def test_connection():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.connect((COORDINATOR_HOST, COORDINATOR_PORT))
        sock.settimeout(5.0)

        # Send test message
        msg = {"type": "register", "agent_name": "Cedric"}
        sock.sendall(json.dumps(msg).encode())

        # Get response
        data = sock.recv(4096)
        response = json.loads(data.decode())

        SysMessage(f"Response: {response}")

    except Exception as e:
        SysMessage(f"Error: {e}")
    finally:
        sock.close()

test_connection()
```

---

## Part 6: Python Coordinator

### 6.1 Install Dependencies

```bash
cd /path/to/uo_agents
pip install -r requirements.txt
# or
pip install requests pyyaml
```

### 6.2 Verify Ollama Connection

```bash
python -c "import requests; print(requests.get('http://localhost:11434/api/tags').json())"
```

### 6.3 Start the Coordinator

```bash
# Test mode (no game connection needed)
cd coordinator
python main.py --test

# Server mode (waits for bridge connection)
python main.py
```

---

## Part 7: Putting It All Together

### 7.1 Startup Sequence

1. **Start Ollama** (if not running)
   ```bash
   ollama serve
   ```

2. **Start ServUO**
   ```bash
   cd ServUO
   dotnet run
   ```

3. **Start Python Coordinator**
   ```bash
   cd uo_agents/coordinator
   python main.py
   ```
   You should see: `Coordinator server listening on 127.0.0.1:9999`

4. **Launch ClassicUO**
   - Connect to 127.0.0.1:2593
   - Log in as Cedric

5. **Run the Bridge Macro**
   - In ClassicAssist, run the AgentBridge macro
   - Should see: `[Agent] Connected as Cedric`

### 7.2 Testing

With another client (or a friend), approach Cedric and say something:

```
Traveler: Hail, blacksmith!
Cedric: *should respond via the agent system*
```

### 7.3 Troubleshooting

| Problem | Check |
|---------|-------|
| Bridge won't connect | Is coordinator running? Check port 9999 |
| No LLM response | Is Ollama running? `curl localhost:11434/api/tags` |
| ServUO won't start | Check DataPath in Config/Server.cfg |
| ClassicUO black screen | Wrong client files or version mismatch |
| Cedric doesn't speak | Check ClassicAssist console for errors |

### 7.4 Logs

- **Coordinator**: Check terminal output
- **ClassicAssist**: Check the system messages in-game
- **ServUO**: Check `Logs/` folder

---

## Part 8: Next Steps

Once Cedric is responding in-game:

1. **Tune the prompts** - Adjust personality in config.yaml
2. **Add more agents** - Run multiple ClassicUO instances with different characters
3. **Implement movement** - Have agents wander between locations
4. **Add the drives system** - Give agents internal motivation

---

## Quick Reference

| Component | Port | Command |
|-----------|------|---------|
| Ollama | 11434 | `ollama serve` |
| ServUO | 2593 | `dotnet run` in ServUO folder |
| Coordinator | 9999 | `python main.py` in coordinator folder |
| ClassicUO | - | Launch .exe |

## File Locations

```
uo_agents/
├── config.yaml           # Agent definitions
├── coordinator/
│   ├── main.py          # Start this
│   ├── agents/          # Agent logic
│   ├── actions/         # Command parsing
│   └── llm/             # Ollama client
└── scripts/
    └── agent_bridge.py  # Copy to ClassicAssist

ServUO/
├── Config/Server.cfg    # Set DataPath here
└── ServUO.csproj        # Build/run target

ClassicUO/
├── ClassicUO.exe
├── ClassicAssist.dll
└── settings.json        # Connection settings
```
