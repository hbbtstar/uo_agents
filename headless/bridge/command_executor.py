"""Translates coordinator commands into UO protocol packets."""

import logging

from ..protocol.connection import UOConnection
from ..protocol import outgoing
from ..world.state import GameWorld
from .movement import MovementController

log = logging.getLogger(__name__)


class CommandExecutor:
    """Executes coordinator commands by sending UO protocol packets."""

    def __init__(self, conn: UOConnection, world: GameWorld):
        self.conn = conn
        self.world = world
        self.movement = MovementController(conn, world)

    async def execute(self, command: dict):
        """Execute a command dict from the coordinator."""
        if not command:
            return

        cmd_type = command.get("type")

        try:
            if cmd_type == "say":
                text = command.get("text", "")
                if text:
                    await self.conn.send(outgoing.build_ascii_speech(text))
                    log.info("Said: %s", text[:50])

            elif cmd_type == "emote":
                text = command.get("text", "")
                if text:
                    await self.conn.send(outgoing.build_ascii_speech(f"*{text}*"))
                    log.info("Emoted: %s", text[:30])

            elif cmd_type == "move":
                x = command.get("x")
                y = command.get("y")
                if x is not None and y is not None:
                    await self.movement.move_toward(x, y)
                    log.info("Moving toward (%d, %d)", x, y)

            elif cmd_type == "attack":
                serial = command.get("serial")
                if serial:
                    # Enable war mode first
                    await self.conn.send(outgoing.build_war_mode(True))
                    await self.conn.send(outgoing.build_attack(serial))
                    self.world.player.war_mode = True
                    self.world.current_target = serial
                    log.info("Attacking: 0x%08X", serial)

            elif cmd_type == "use" or cmd_type == "use_item":
                serial = command.get("serial")
                if serial:
                    await self.conn.send(outgoing.build_double_click(serial))
                    log.info("Using: 0x%08X", serial)

            elif cmd_type == "loot":
                serial = command.get("serial")
                if serial:
                    await self.conn.send(outgoing.build_double_click(serial))
                    log.info("Looting: 0x%08X", serial)

            elif cmd_type == "flee":
                # Turn off war mode
                await self.conn.send(outgoing.build_war_mode(False))
                self.world.player.war_mode = False
                self.world.current_target = None
                x = command.get("x")
                y = command.get("y")
                if x is not None and y is not None:
                    await self.movement.move_toward(x, y)
                    log.info("Fleeing to (%d, %d)", x, y)

            elif cmd_type == "wait":
                pass  # do nothing

            elif cmd_type == "use_skill":
                skill = command.get("skill", "")
                if skill:
                    # UseSkill is sent as 0x12 (text command)
                    await self.conn.send(outgoing.build_ascii_speech(f".useskill {skill}"))
                    log.info("Using skill: %s", skill)

            else:
                log.warning("Unknown command type: %s", cmd_type)

        except Exception as e:
            log.error("Command execution error: %s", e)
