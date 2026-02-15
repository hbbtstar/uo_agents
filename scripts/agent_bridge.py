"""
Agent Bridge for ClassicAssist
Connects the game client to the Python coordinator.

Copy this file's contents into a ClassicAssist Python macro.

HOW TO USE:
1. Open ClassicAssist in ClassicUO
2. Go to Macros tab → New macro
3. Set to Python scripting mode
4. Paste this entire script
5. Edit AGENT_NAME to match your character
6. Run the macro

REQUIREMENTS:
- Coordinator must be running: python coordinator/main.py
- Character name must match an agent in config.yaml
"""

import socket
import json
import time

# ============================================================
# CONFIGURATION - Edit these for your setup
# ============================================================
COORDINATOR_HOST = "127.0.0.1"
COORDINATOR_PORT = 9999
AGENT_NAME = "Cedric"  # Must match config.yaml
TICK_INTERVAL = 2.0    # Seconds between updates

# Known locations for context (must match config.yaml)
KNOWN_LOCATIONS = {
    "Britain Forge": (1416, 1696, 20),
    "Britain Bank": (1438, 1690, 20),
    "The Salty Dog Tavern": (1420, 1710, 20),
    "Britain Market": (1400, 1700, 20),
    "Covetous Entrance": (2498, 916, 20),
    "Destard Entrance": (1176, 2637, 20),
    "Despise Entrance": (1296, 1082, 20),
    "Shame Entrance": (511, 1565, 20),
    "Britain Moongate": (1336, 1997, 20),
    "Britain Healer": (1454, 1694, 20),
    "Mining Cave": (2559, 488, 20),
}

# ============================================================
# BRIDGE CLASS
# ============================================================

class AgentBridge:
    """Bridges ClassicAssist to the Python coordinator."""

    def __init__(self):
        self.socket = None
        self.last_chat = []
        self.connected = False

    def connect(self):
        """Connect to the coordinator."""
        try:
            self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.socket.connect((COORDINATOR_HOST, COORDINATOR_PORT))
            self.socket.settimeout(10.0)

            # Register this agent
            self.send({"type": "register", "agent_name": AGENT_NAME})
            response = self.receive()

            if response.get("status") == "ok":
                SysMessage(f"[Agent] Connected as {AGENT_NAME}")
                self.connected = True
                return True
            else:
                SysMessage(f"[Agent] Registration failed: {response.get('message', 'Unknown error')}")
                return False

        except Exception as e:
            SysMessage(f"[Agent] Connection failed: {e}")
            return False

    def disconnect(self):
        """Disconnect from coordinator."""
        if self.socket:
            try:
                self.socket.close()
            except:
                pass
        self.connected = False
        SysMessage("[Agent] Disconnected")

    def send(self, data):
        """Send JSON message to coordinator."""
        try:
            msg = json.dumps(data).encode('utf-8')
            self.socket.sendall(msg)
        except Exception as e:
            SysMessage(f"[Agent] Send error: {e}")
            raise

    def receive(self):
        """Receive JSON message from coordinator."""
        try:
            data = self.socket.recv(8192)
            if data:
                return json.loads(data.decode('utf-8'))
            return {}
        except socket.timeout:
            return {"status": "timeout"}
        except Exception as e:
            SysMessage(f"[Agent] Receive error: {e}")
            raise

    # --------------------------------------------------------
    # Game State Gathering
    # --------------------------------------------------------

    def get_game_state(self):
        """Gather current game state to send to coordinator."""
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
            "max_mana": Player.ManaMax,
            "stamina": Player.Stamina,
            "max_stamina": Player.StaminaMax,
            "nearby_players": self.get_nearby_players(),
            "nearby_mobiles": self.get_nearby_mobiles(),
            "nearby_items": self.get_nearby_items(),
            "recent_chat": self.last_chat,
            "combat": self.get_combat_state(),
            "inventory": self.get_inventory_state(),
        }

        # Clear chat after sending
        self.last_chat = []

        return state

    def get_combat_state(self):
        """Get current combat state."""
        # Check if we're in war mode (combat stance)
        in_combat = False
        current_target = None
        attacking_me = []

        try:
            in_combat = Player.WarMode
        except:
            pass

        # Find mobiles attacking us (those within 2 tiles and hostile)
        for mobile in World.Mobiles:
            if mobile.Serial == Player.Serial:
                continue
            dist = self.distance_to(mobile.X, mobile.Y)
            if dist <= 2 and int(mobile.Notoriety) in (4, 5, 6):
                attacking_me.append(int(mobile.Serial))
                in_combat = True

        return {
            "in_combat": in_combat,
            "current_target": current_target,
            "attacking_me": attacking_me,
        }

    def get_inventory_state(self):
        """Get inventory snapshot."""
        gold = 0
        healing_potions = 0
        cure_potions = 0
        equipped_weapon = ""
        weight = 0
        max_weight = 400

        try:
            gold = Player.Gold
            weight = Player.Weight
            max_weight = Player.MaxWeight
        except:
            pass

        # Count potions in backpack
        try:
            backpack = Player.Backpack
            if backpack:
                for item in backpack.Container:
                    name = (item.Name or "").lower()
                    if "greater heal" in name or "healing potion" in name:
                        healing_potions += 1
                    elif "cure" in name:
                        cure_potions += 1
        except:
            pass

        # Get equipped weapon
        try:
            weapon = Player.GetItemOnLayer("OneHanded") or Player.GetItemOnLayer("TwoHanded")
            if weapon:
                equipped_weapon = weapon.Name or "weapon"
        except:
            pass

        return {
            "gold": gold,
            "healing_potions": healing_potions,
            "cure_potions": cure_potions,
            "equipped_weapon": equipped_weapon,
            "weight": weight,
            "max_weight": max_weight,
        }

    def get_location_name(self):
        """Determine location name from coordinates."""
        x, y = Player.X, Player.Y

        for name, (lx, ly, radius) in KNOWN_LOCATIONS.items():
            if abs(x - lx) < radius and abs(y - ly) < radius:
                return name

        # Default to coordinates
        return f"Britain ({x}, {y})"

    def get_nearby_players(self):
        """Get list of nearby player characters."""
        players = []

        for mobile in World.Mobiles:
            # Skip self
            if mobile.Serial == Player.Serial:
                continue

            # Calculate distance
            dist = self.distance_to(mobile.X, mobile.Y)

            # Only include if close enough
            if dist > 15:
                continue

            # Include all nearby mobiles that could be players
            players.append({
                "name": mobile.Name or "Unknown",
                "serial": int(mobile.Serial),
                "distance": dist,
                "direction": self.direction_to(mobile.X, mobile.Y),
                "notoriety": int(mobile.Notoriety)
            })

        return players

    def get_nearby_mobiles(self):
        """Get nearby NPCs and monsters (non-players)."""
        mobiles = []

        for mobile in World.Mobiles:
            if mobile.Serial == Player.Serial:
                continue

            dist = self.distance_to(mobile.X, mobile.Y)
            if dist > 15:
                continue

            hits = 0
            hits_max = 0
            is_dead = False
            try:
                hits = int(mobile.Hits)
                hits_max = int(mobile.HitsMax)
                is_dead = mobile.IsDead if hasattr(mobile, 'IsDead') else (hits <= 0 and hits_max > 0)
            except:
                pass

            mobiles.append({
                "name": mobile.Name or "Unknown",
                "serial": int(mobile.Serial),
                "distance": dist,
                "direction": self.direction_to(mobile.X, mobile.Y),
                "notoriety": int(mobile.Notoriety),
                "hits": hits,
                "hits_max": hits_max,
                "is_dead": is_dead,
            })

        return mobiles

    def get_nearby_items(self):
        """Get interesting nearby ground items."""
        items = []

        for item in World.Items:
            dist = self.distance_to(item.X, item.Y)

            if dist > 5:
                continue

            name = item.Name or "item"
            is_corpse = "corpse" in name.lower() or "remains" in name.lower()

            items.append({
                "name": name,
                "serial": int(item.Serial),
                "distance": dist,
                "is_corpse": is_corpse,
            })

            # Limit to prevent huge lists
            if len(items) >= 10:
                break

        return items

    def distance_to(self, x, y):
        """Chebyshev distance (max of dx, dy) - UO standard."""
        return max(abs(Player.X - x), abs(Player.Y - y))

    def direction_to(self, x, y):
        """Get cardinal direction to a point."""
        dx = x - Player.X
        dy = y - Player.Y

        if abs(dx) > abs(dy):
            return "east" if dx > 0 else "west"
        else:
            return "south" if dy > 0 else "north"

    # --------------------------------------------------------
    # Command Execution
    # --------------------------------------------------------

    def execute_command(self, command):
        """Execute a command from the coordinator."""
        if not command:
            return

        cmd_type = command.get("type")

        try:
            if cmd_type == "say":
                text = command.get("text", "")
                if text:
                    Msg(text)
                    SysMessage(f"[Agent] Said: {text[:50]}...")

            elif cmd_type == "emote":
                text = command.get("text", "")
                if text:
                    # UO emote format
                    Msg(f"*{text}*")
                    SysMessage(f"[Agent] Emoted: {text[:30]}...")

            elif cmd_type == "move":
                x = command.get("x")
                y = command.get("y")
                z = command.get("z", 0)
                if x is not None and y is not None:
                    Pathfind(x, y, z)
                    SysMessage(f"[Agent] Moving to ({x}, {y}, {z})")

            elif cmd_type == "wait":
                # Explicit wait - do nothing
                duration = command.get("duration", 1000)
                SysMessage(f"[Agent] Waiting...")

            elif cmd_type == "use":
                target = command.get("target")
                serial = command.get("serial")
                if serial:
                    UseObject(serial)
                    SysMessage(f"[Agent] Using item: {target} ({serial})")
                else:
                    SysMessage(f"[Agent] Use - no serial: {target}")

            elif cmd_type == "attack":
                serial = command.get("serial")
                if serial:
                    Attack(serial)
                    SysMessage(f"[Agent] Attacking: {serial}")
                else:
                    SysMessage(f"[Agent] Attack - no serial")

            elif cmd_type == "flee":
                x = command.get("x")
                y = command.get("y")
                z = command.get("z", 0)
                # Turn off war mode and run
                try:
                    WarMode("off")
                except:
                    pass
                if x is not None and y is not None:
                    Pathfind(x, y, z)
                    SysMessage(f"[Agent] Fleeing to ({x}, {y})")
                else:
                    # Run in a random direction away from danger
                    SysMessage("[Agent] Fleeing!")

            elif cmd_type == "use_item":
                serial = command.get("serial")
                if serial:
                    UseObject(serial)
                    SysMessage(f"[Agent] Using item: {serial}")

            elif cmd_type == "loot":
                serial = command.get("serial")
                if serial:
                    UseObject(serial)
                    Pause(500)
                    SysMessage(f"[Agent] Looting: {serial}")

            elif cmd_type == "use_skill":
                skill_name = command.get("skill")
                if skill_name:
                    UseSkill(skill_name)
                    SysMessage(f"[Agent] Using skill: {skill_name}")

            elif cmd_type == "buy":
                SysMessage("[Agent] Buy not yet implemented")

            elif cmd_type == "sell":
                SysMessage("[Agent] Sell not yet implemented")

            else:
                SysMessage(f"[Agent] Unknown command: {cmd_type}")

        except Exception as e:
            SysMessage(f"[Agent] Command error: {e}")

    # --------------------------------------------------------
    # Chat Capture
    # --------------------------------------------------------

    def add_chat(self, speaker, text):
        """Add a chat message to the buffer."""
        if speaker and text and speaker != AGENT_NAME:
            self.last_chat.append({
                "speaker": speaker,
                "text": text
            })
            # Keep buffer small
            self.last_chat = self.last_chat[-5:]

    # --------------------------------------------------------
    # Main Loop
    # --------------------------------------------------------

    def tick(self):
        """Single tick: send state, receive command, execute."""
        try:
            # Gather game state
            state = self.get_game_state()

            # Send to coordinator
            self.send({
                "type": "tick",
                "agent_name": AGENT_NAME,
                "state": state
            })

            # Wait for response
            response = self.receive()

            # Handle response
            if response.get("status") == "timeout":
                return True  # Normal timeout, continue

            if response.get("status") == "error":
                SysMessage(f"[Agent] Error: {response.get('message')}")
                return True

            # Execute command if present
            if "command" in response:
                self.execute_command(response["command"])

            return True

        except socket.timeout:
            # Normal - coordinator just didn't respond yet
            return True

        except (ConnectionResetError, BrokenPipeError):
            SysMessage("[Agent] Connection lost")
            return False

        except Exception as e:
            SysMessage(f"[Agent] Tick error: {e}")
            return True  # Continue despite errors

    def run(self):
        """Main run loop."""
        SysMessage(f"[Agent] Starting bridge for {AGENT_NAME}...")

        if not self.connect():
            SysMessage("[Agent] Failed to connect. Is the coordinator running?")
            return

        SysMessage("[Agent] Entering main loop. Use Stop() to end.")

        try:
            while not Stop():
                if not self.tick():
                    # Connection lost, try to reconnect
                    SysMessage("[Agent] Attempting reconnection...")
                    Pause(3000)
                    if not self.connect():
                        SysMessage("[Agent] Reconnection failed. Stopping.")
                        break

                # Wait between ticks
                Pause(int(TICK_INTERVAL * 1000))

        finally:
            self.disconnect()
            SysMessage("[Agent] Bridge stopped.")


# ============================================================
# SPEECH CAPTURE (Optional - depends on CA version)
# ============================================================

bridge = AgentBridge()

# Try to hook into speech events for chat capture
# Uncomment and adjust based on your ClassicAssist version
#
# try:
#     from Assistant import Engine
#
#     def on_speech(sender, args):
#         if hasattr(args, 'Mobile') and args.Mobile:
#             bridge.add_chat(args.Mobile.Name, args.Speech)
#
#     Engine.PacketHandler.OnASCIISpeech += on_speech
#     Engine.PacketHandler.OnUnicodeSpeech += on_speech
# except:
#     pass


# ============================================================
# RUN
# ============================================================

bridge.run()
