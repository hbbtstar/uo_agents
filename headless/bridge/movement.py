"""Tile-by-tile direction-based movement for UO protocol.

UO directions: North=0, NE=1, East=2, SE=3, South=4, SW=5, West=6, NW=7

Movement uses a windowed ACK system: up to 4 unACKed moves at a time,
sequence number wraps at 255.
"""

import logging
import math

from ..protocol.connection import UOConnection
from ..protocol import outgoing
from ..world.state import GameWorld

log = logging.getLogger(__name__)

# UO direction constants
DIR_NORTH = 0
DIR_NE = 1
DIR_EAST = 2
DIR_SE = 3
DIR_SOUTH = 4
DIR_SW = 5
DIR_WEST = 6
DIR_NW = 7

# Maximum unACKed movement requests
MAX_PENDING_MOVES = 4


def calculate_direction(dx: int, dy: int) -> int:
    """Calculate UO direction from delta x/y.

    In UO: +X = east, +Y = south, so:
    North = (0, -1), East = (1, 0), South = (0, 1), West = (-1, 0)
    """
    if dx == 0 and dy == 0:
        return -1  # no movement needed

    # Normalize to get dominant direction
    adx = abs(dx)
    ady = abs(dy)

    if adx > ady * 2:
        # Mostly horizontal
        return DIR_EAST if dx > 0 else DIR_WEST
    elif ady > adx * 2:
        # Mostly vertical
        return DIR_SOUTH if dy > 0 else DIR_NORTH
    else:
        # Diagonal
        if dx > 0 and dy < 0:
            return DIR_NE
        elif dx > 0 and dy > 0:
            return DIR_SE
        elif dx < 0 and dy > 0:
            return DIR_SW
        else:
            return DIR_NW


class MovementController:
    """Handles tile-by-tile movement toward a target."""

    def __init__(self, conn: UOConnection, world: GameWorld):
        self.conn = conn
        self.world = world

    async def move_toward(self, target_x: int, target_y: int):
        """Send one movement request toward the target position.

        Only sends if we have room in the pending window (max 4 unACKed).
        """
        player = self.world.player

        if player.move_pending >= MAX_PENDING_MOVES:
            log.debug("Movement window full (%d pending), waiting for ACKs",
                      player.move_pending)
            return

        dx = target_x - player.x
        dy = target_y - player.y

        direction = calculate_direction(dx, dy)
        if direction < 0:
            return  # already at target

        seq = player.move_sequence
        await self.conn.send(
            outgoing.build_movement_request(direction, seq)
        )

        player.move_sequence = (seq + 1) & 0xFF
        player.move_pending += 1
        player.direction = direction

        # Optimistically update position (will be corrected by server if wrong)
        if direction == DIR_NORTH:
            player.y -= 1
        elif direction == DIR_NE:
            player.x += 1
            player.y -= 1
        elif direction == DIR_EAST:
            player.x += 1
        elif direction == DIR_SE:
            player.x += 1
            player.y += 1
        elif direction == DIR_SOUTH:
            player.y += 1
        elif direction == DIR_SW:
            player.x -= 1
            player.y += 1
        elif direction == DIR_WEST:
            player.x -= 1
        elif direction == DIR_NW:
            player.x -= 1
            player.y -= 1
