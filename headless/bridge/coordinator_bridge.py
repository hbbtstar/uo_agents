"""JSON tick sender matching the exact format from scripts/agent_bridge.py.

Connects to the coordinator on port 9999 and sends periodic ticks with
game world state. Receives commands in response.
"""

import json
import logging
import socket
import time

from ..world.state import GameWorld

log = logging.getLogger(__name__)


class CoordinatorBridge:
    """Bridges the headless client to the Python coordinator."""

    def __init__(self, agent_name: str, host: str = "127.0.0.1", port: int = 9999):
        self.agent_name = agent_name
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None
        self.connected = False

    def connect(self) -> bool:
        """Connect and register with the coordinator."""
        try:
            self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self._sock.connect((self.host, self.port))
            self._sock.settimeout(10.0)

            self._send({"type": "register", "agent_name": self.agent_name})
            response = self._receive()

            if response.get("status") == "ok":
                self.connected = True
                log.info("Registered with coordinator as '%s'", self.agent_name)
                return True
            else:
                log.error("Registration failed: %s", response.get("message", "unknown"))
                return False
        except Exception as e:
            log.error("Coordinator connection failed: %s", e)
            return False

    def disconnect(self):
        """Disconnect from coordinator."""
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
        self._sock = None
        self.connected = False

    def tick(self, world: GameWorld) -> dict | None:
        """Send a tick with current world state, return the command (if any)."""
        if not self.connected:
            return None

        try:
            state = self._build_state(world)
            self._send({
                "type": "tick",
                "agent_name": self.agent_name,
                "state": state,
            })

            response = self._receive()
            if response.get("status") == "timeout":
                return None
            if response.get("status") == "error":
                log.warning("Coordinator error: %s", response.get("message"))
                return None

            # Clear chat after sending
            world.recent_chat.clear()

            return response.get("command")

        except socket.timeout:
            return None
        except (ConnectionResetError, BrokenPipeError):
            log.warning("Coordinator connection lost")
            self.connected = False
            return None
        except Exception as e:
            log.error("Tick error: %s", e)
            return None

    def _build_state(self, world: GameWorld) -> dict:
        """Build the tick state dict matching agent_bridge.py format exactly."""
        player = world.player

        # Nearby players and mobiles (within 15 tiles)
        nearby = world.nearby_mobiles(max_dist=15)
        nearby_players = []
        nearby_mobiles = []

        for mob in nearby:
            dist = world.distance_to(mob.x, mob.y)
            entry = {
                "name": mob.name or "Unknown",
                "serial": mob.serial,
                "distance": dist,
                "direction": world.direction_to(mob.x, mob.y),
                "notoriety": mob.notoriety,
                "hits": mob.hits,
                "hits_max": mob.hits_max,
                "is_dead": mob.is_dead,
            }
            nearby_mobiles.append(entry)
            # Also add to players list (bridge doesn't distinguish)
            nearby_players.append({
                "name": mob.name or "Unknown",
                "serial": mob.serial,
                "distance": dist,
                "direction": world.direction_to(mob.x, mob.y),
                "notoriety": mob.notoriety,
            })

        # Nearby items (within 5 tiles, max 10)
        items = world.nearby_items(max_dist=5, max_count=10)
        nearby_items = []
        for item in items:
            name = item.name or "item"
            nearby_items.append({
                "name": name,
                "serial": item.serial,
                "distance": world.distance_to(item.x, item.y),
                "is_corpse": item.is_corpse,
            })

        # Combat state
        attacking_me = []
        in_combat = player.war_mode
        for mob in nearby:
            dist = world.distance_to(mob.x, mob.y)
            if dist <= 2 and mob.notoriety in (4, 5, 6):
                attacking_me.append(mob.serial)
                in_combat = True

        # Check recent damage
        if world.last_damage_time and (time.time() - world.last_damage_time) < 5:
            in_combat = True

        # Inventory
        healing_potions = 0
        cure_potions = 0
        equipped_weapon = ""
        for item in world.get_backpack_items():
            name = (item.name or "").lower()
            if "greater heal" in name or "healing potion" in name:
                healing_potions += 1
            elif "cure" in name:
                cure_potions += 1

        # Check equipped weapon layers (1=one-handed, 2=two-handed)
        for item in world.items.values():
            if item.container == player.serial and item.layer in (1, 2):
                equipped_weapon = item.name or "weapon"
                break

        return {
            "location": world.get_location_name(),
            "position": {
                "x": player.x,
                "y": player.y,
                "z": player.z,
            },
            "health": player.hits,
            "max_health": player.hits_max,
            "mana": player.mana,
            "max_mana": player.mana_max,
            "stamina": player.stamina,
            "max_stamina": player.stamina_max,
            "nearby_players": nearby_players,
            "nearby_mobiles": nearby_mobiles,
            "nearby_items": nearby_items,
            "recent_chat": list(world.recent_chat),
            "combat": {
                "in_combat": in_combat,
                "current_target": world.current_target,
                "attacking_me": attacking_me,
            },
            "inventory": {
                "gold": player.gold,
                "healing_potions": healing_potions,
                "cure_potions": cure_potions,
                "equipped_weapon": equipped_weapon,
                "weight": player.weight,
                "max_weight": player.max_weight,
            },
        }

    def _send(self, data: dict):
        msg = json.dumps(data).encode("utf-8")
        self._sock.sendall(msg)

    def _receive(self) -> dict:
        try:
            data = self._sock.recv(8192)
            if data:
                return json.loads(data.decode("utf-8"))
            return {}
        except socket.timeout:
            return {"status": "timeout"}
