"""HeadlessClient orchestrator — ties protocol + world + bridge together."""

import asyncio
import logging
import time

from .protocol.connection import UOConnection
from .protocol.login import perform_login, LoginError
from .protocol.incoming import dispatch_packet
from .world.state import GameWorld
from .bridge.coordinator_bridge import CoordinatorBridge
from .bridge.command_executor import CommandExecutor

log = logging.getLogger(__name__)

TICK_INTERVAL = 2.0  # seconds between coordinator ticks


class HeadlessClient:
    """Headless UO client that connects to ServUO and bridges to the coordinator."""

    def __init__(
        self,
        server_host: str = "127.0.0.1",
        server_port: int = 2593,
        username: str = "admin",
        password: str = "admin",
        char_name: str = "Aldric",
        coordinator_host: str = "127.0.0.1",
        coordinator_port: int = 9999,
    ):
        self.server_host = server_host
        self.server_port = server_port
        self.username = username
        self.password = password
        self.char_name = char_name

        self.conn = UOConnection()
        self.world = GameWorld()
        self.bridge = CoordinatorBridge(char_name, coordinator_host, coordinator_port)
        self.executor = CommandExecutor(self.conn, self.world)

        self._running = False

    async def run(self):
        """Main entry point: login, then enter the tick loop."""
        log.info("=== Headless UO Client starting ===")
        log.info("Server: %s:%d  User: %s  Char: %s",
                 self.server_host, self.server_port, self.username, self.char_name)

        # Phase 1: Login to ServUO
        try:
            result, initial_packets = await perform_login(
                self.conn,
                self.server_host,
                self.server_port,
                self.username,
                self.password,
                self.char_name,
            )
        except LoginError as e:
            log.error("Login failed: %s", e)
            return

        # Initialize world state from login result
        self.world.player.serial = result.player_serial
        self.world.player.body_id = result.body_id
        self.world.player.x = result.x
        self.world.player.y = result.y
        self.world.player.z = result.z
        self.world.player.direction = result.direction
        self.world.player.name = self.char_name

        # Process initial packets received during login
        for pkt in initial_packets:
            dispatch_packet(pkt, self.world)

        log.info("Logged in as %s at (%d, %d, %d)",
                 self.char_name, self.world.player.x, self.world.player.y,
                 self.world.player.z)

        # Phase 2: Connect to coordinator
        if not self.bridge.connect():
            log.warning("Coordinator not available, running without bridge")

        # Phase 3: Main loop
        self._running = True
        try:
            await self._main_loop()
        except KeyboardInterrupt:
            log.info("Interrupted")
        except Exception as e:
            log.error("Fatal error: %s", e, exc_info=True)
        finally:
            self._running = False
            self.bridge.disconnect()
            await self.conn.disconnect()
            log.info("=== Headless UO Client stopped ===")

    async def _main_loop(self):
        """Process packets, send ticks, execute commands."""
        last_tick = 0

        while self._running and self.conn.connected:
            # Process all available incoming packets (non-blocking batch)
            await self._process_packets()

            # Send coordinator tick at interval
            now = time.time()
            if now - last_tick >= TICK_INTERVAL:
                last_tick = now
                await self._do_tick()

            # Brief sleep to avoid busy-waiting
            await asyncio.sleep(0.05)

    async def _process_packets(self):
        """Process incoming packets without blocking for too long."""
        # Read packets with a short timeout to stay responsive
        try:
            # Use wait_for to bound how long we block
            packet = await asyncio.wait_for(
                self.conn.recv_packet(),
                timeout=0.1,
            )
            if packet is None:
                self._running = False
                return
            dispatch_packet(packet, self.world)
        except asyncio.TimeoutError:
            pass  # no packet available right now
        except Exception as e:
            log.warning("Packet processing error: %s", e)

    async def _do_tick(self):
        """Send a tick to the coordinator and execute the response command."""
        if not self.bridge.connected:
            # Try reconnecting
            if not self.bridge.connect():
                return

        command = self.bridge.tick(self.world)
        if command:
            await self.executor.execute(command)
