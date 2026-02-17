"""Login sequence state machine for UO protocol.

Login flow:
1. Connect to login server
2. Send LoginSeed (0xEF)
3. Send AccountLogin (0x80)
4. Receive ServerList (0xA8) or LoginRejected (0x82)
5. Send PlayServer (0xA0)
6. Receive Relay (0x8C) with game server address + auth ID
7. Disconnect, reconnect to game server
8. Send LoginSeed (0xEF) again
9. Send GameLogin (0x91)
10. Server enables compression; receive SupportedFeatures (0xB9) + CharList (0xA9)
11. Send PlayCharacter (0x5D)
12. Receive LoginConfirm (0x1B) ... LoginComplete (0x55)
"""

import asyncio
import logging
import struct

from .connection import UOConnection
from .packet_reader import PacketReader
from . import outgoing

log = logging.getLogger(__name__)


class LoginError(Exception):
    """Raised when login fails."""
    pass


class LoginResult:
    """Result of a successful login sequence."""

    def __init__(self):
        self.player_serial: int = 0
        self.body_id: int = 0
        self.x: int = 0
        self.y: int = 0
        self.z: int = 0
        self.direction: int = 0
        self.map_width: int = 0
        self.map_height: int = 0


async def perform_login(
    conn: UOConnection,
    host: str,
    port: int,
    username: str,
    password: str,
    char_name: str,
) -> LoginResult:
    """Execute the full login sequence, returning a LoginResult.

    This handles both the login server and game server phases.
    """
    # Phase 1: Login server
    await conn.connect(host, port)

    # Send login seed
    ip_bytes = b"\x7f\x00\x00\x01"  # 127.0.0.1
    await conn.send(outgoing.build_login_seed(ip_bytes))
    await conn.send(outgoing.build_account_login(username, password))

    # Wait for server list or rejection
    server_list = None
    while True:
        pkt = await conn.recv_packet()
        if pkt is None:
            raise LoginError("Connection closed during login")

        pid = pkt[0]
        if pid == 0x82:
            reason = pkt[1] if len(pkt) > 1 else 0xFF
            raise LoginError(f"Login rejected (reason: 0x{reason:02X})")
        elif pid == 0xA8:
            server_list = _parse_server_list(pkt)
            break
        else:
            log.debug("Ignoring packet 0x%02X during login phase 1", pid)

    if not server_list:
        raise LoginError("Empty server list")

    log.info("Server list: %s", [s["name"] for s in server_list])

    # Select first server
    await conn.send(outgoing.build_play_server(0))

    # Wait for relay
    auth_id = 0
    relay_host = host
    relay_port = port
    while True:
        pkt = await conn.recv_packet()
        if pkt is None:
            raise LoginError("Connection closed waiting for relay")

        pid = pkt[0]
        if pid == 0x8C:
            relay_host, relay_port, auth_id = _parse_relay(pkt)
            break
        else:
            log.debug("Ignoring packet 0x%02X waiting for relay", pid)

    log.info("Relay to %s:%d (auth=0x%08X)", relay_host, relay_port, auth_id)

    # Phase 2: Game server
    await conn.disconnect()
    await conn.connect(relay_host, relay_port)

    # Send login seed + game login
    await conn.send(outgoing.build_login_seed(ip_bytes))
    await conn.send(outgoing.build_game_login(auth_id, username, password))

    # Server enables compression after accepting GameLogin
    conn.enable_compression()

    # Wait for character list
    char_index = -1
    while True:
        pkt = await conn.recv_packet()
        if pkt is None:
            raise LoginError("Connection closed waiting for char list")

        pid = pkt[0]
        if pid == 0x82:
            reason = pkt[1] if len(pkt) > 1 else 0xFF
            raise LoginError(f"Game login rejected (reason: 0x{reason:02X})")
        elif pid == 0xA9:
            char_index = _parse_char_list(pkt, char_name)
            break
        elif pid == 0xB9:
            log.debug("Received SupportedFeatures")
        else:
            log.debug("Ignoring packet 0x%02X during char list phase", pid)

    if char_index < 0:
        raise LoginError(f"Character '{char_name}' not found in character list")

    log.info("Selecting character '%s' at slot %d", char_name, char_index)
    await conn.send(outgoing.build_play_character(char_index))

    # Wait for LoginConfirm (0x1B) and LoginComplete (0x55)
    result = LoginResult()
    got_confirm = False
    got_complete = False

    # Collect initial packets until we get LoginComplete
    initial_packets = []
    while not got_complete:
        pkt = await conn.recv_packet()
        if pkt is None:
            raise LoginError("Connection closed during character login")

        pid = pkt[0]
        if pid == 0x1B:
            _parse_login_confirm(pkt, result)
            got_confirm = True
            log.info("LoginConfirm: serial=0x%08X pos=(%d,%d,%d)",
                     result.player_serial, result.x, result.y, result.z)
        elif pid == 0x55:
            got_complete = True
            log.info("LoginComplete")
        else:
            # Store other packets for later processing by world state
            initial_packets.append(pkt)

    if not got_confirm:
        raise LoginError("Never received LoginConfirm")

    # Send client version
    await conn.send(outgoing.build_client_version())

    return result, initial_packets


def _parse_server_list(data: bytes) -> list:
    """Parse 0xA8 ServerList packet."""
    r = PacketReader(data)
    r.skip(1)  # packet ID
    r.skip(2)  # length
    r.skip(1)  # unknown (0x5D)
    count = r.read_uint16()

    servers = []
    for _ in range(count):
        idx = r.read_uint16()
        name = r.read_ascii(32)
        full_pct = r.read_byte()
        tz = r.read_byte()
        ip_int = r.read_uint32()
        servers.append({
            "index": idx,
            "name": name,
            "full_pct": full_pct,
            "timezone": tz,
            "ip": ip_int,
        })
    return servers


def _parse_relay(data: bytes) -> tuple:
    """Parse 0x8C Relay/ServerRedirect packet.

    Returns (host_str, port, auth_id).
    """
    r = PacketReader(data)
    r.skip(1)  # packet ID
    # IP is 4 bytes in network byte order
    ip0 = r.read_byte()
    ip1 = r.read_byte()
    ip2 = r.read_byte()
    ip3 = r.read_byte()
    port = r.read_uint16()
    auth_id = r.read_uint32()

    host = f"{ip0}.{ip1}.{ip2}.{ip3}"
    # ServUO often relays to 0.0.0.0 when running locally
    if host == "0.0.0.0":
        host = "127.0.0.1"

    return host, port, auth_id


def _parse_char_list(data: bytes, target_name: str) -> int:
    """Parse 0xA9 CharacterList packet.

    Returns the slot index of the character matching target_name, or -1.
    """
    r = PacketReader(data)
    r.skip(1)  # packet ID
    r.skip(2)  # length
    count = r.read_byte()

    target_lower = target_name.lower()
    found_index = -1

    for i in range(count):
        name = r.read_ascii(30)
        r.skip(30)  # password space
        if name.lower() == target_lower:
            found_index = i
        log.debug("  Char slot %d: '%s'", i, name)

    # Skip remaining packet data (cities, flags, etc.)
    return found_index


def _parse_login_confirm(data: bytes, result: LoginResult):
    """Parse 0x1B LoginConfirm packet into result."""
    r = PacketReader(data)
    r.skip(1)  # packet ID
    result.player_serial = r.read_uint32()
    r.skip(4)  # unknown
    result.body_id = r.read_uint16()
    result.x = r.read_uint16()
    result.y = r.read_uint16()
    result.z = r.read_int16()
    result.direction = r.read_byte()
    r.skip(1)  # unknown
    r.skip(4)  # unknown (-1)
    r.skip(2)  # map x min
    r.skip(2)  # map y min
    result.map_width = r.read_uint16()
    result.map_height = r.read_uint16()
