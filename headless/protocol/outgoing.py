"""Client→server outgoing packet builders for UO protocol."""

import struct
from .packet_writer import PacketWriter


def build_login_seed(ip_bytes: bytes, version: tuple = (7, 0, 23, 1)) -> bytes:
    """0xEF LoginSeed - sent first on each connection.

    21 bytes: packet_id(1) + seed(4) + version_major(4) + version_minor(4)
              + version_revision(4) + version_patch(4)
    """
    pw = PacketWriter(0xEF)
    # Seed = IP as uint32 (or any nonzero value)
    pw.write_bytes(ip_bytes[:4])
    pw.write_uint32(version[0])
    pw.write_uint32(version[1])
    pw.write_uint32(version[2])
    pw.write_uint32(version[3])
    return pw.data


def build_account_login(username: str, password: str) -> bytes:
    """0x80 AccountLogin - 62 bytes.

    packet_id(1) + username(30) + password(30) + next_login_key(1)
    """
    pw = PacketWriter(0x80)
    pw.write_ascii_fixed(username, 30)
    pw.write_ascii_fixed(password, 30)
    pw.write_byte(0x00)  # next login key
    return pw.data


def build_play_server(server_index: int) -> bytes:
    """0xA0 PlayServer - 3 bytes.

    packet_id(1) + server_index(2)
    """
    pw = PacketWriter(0xA0)
    pw.write_uint16(server_index)
    return pw.data


def build_game_login(auth_id: int, username: str, password: str) -> bytes:
    """0x91 GameLogin - 65 bytes.

    packet_id(1) + auth_id(4) + username(30) + password(30)
    """
    pw = PacketWriter(0x91)
    pw.write_uint32(auth_id)
    pw.write_ascii_fixed(username, 30)
    pw.write_ascii_fixed(password, 30)
    return pw.data


def build_play_character(char_index: int) -> bytes:
    """0x5D PlayCharacter - 73 (0x49) bytes.

    packet_id(1) + pattern(4) + char_name(30) + padding(2) +
    client_flags(4) + padding(24) + char_slot(4) + client_ip(4)
    """
    pw = PacketWriter(0x5D)
    pw.write_uint32(0xEDEDEDED)  # magic pattern
    pw.write_ascii_fixed("", 30)  # character name (server uses slot index)
    pw.write_uint16(0)  # padding
    pw.write_uint32(0x0000001F)  # client flags (all expansions)
    pw.write_bytes(b"\x00" * 24)  # third-party auth padding
    pw.write_uint32(char_index)  # character slot
    pw.write_uint32(0x7F000001)  # client IP (127.0.0.1)
    return pw.data


def build_ascii_speech(text: str) -> bytes:
    """0x03 AsciiSpeech - variable length.

    packet_id(1) + length(2) + type(1) + hue(2) + font(2) + text(null-term)
    """
    pw = PacketWriter(0x03)
    pw.write_uint16(0)  # placeholder for length
    pw.write_byte(0x00)  # type: normal speech
    pw.write_uint16(0x0058)  # hue (default)
    pw.write_uint16(0x0003)  # font
    encoded = text.encode("ascii", errors="replace") + b"\x00"
    pw.write_bytes(encoded)
    pw.patch_length()
    return pw.data


def build_attack(serial: int) -> bytes:
    """0x05 Attack - 5 bytes."""
    pw = PacketWriter(0x05)
    pw.write_uint32(serial)
    return pw.data


def build_double_click(serial: int) -> bytes:
    """0x06 DoubleClick/Use - 5 bytes."""
    pw = PacketWriter(0x06)
    pw.write_uint32(serial)
    return pw.data


def build_movement_request(direction: int, sequence: int, fastwalk_key: int = 0) -> bytes:
    """0x02 MovementRequest - 7 bytes.

    packet_id(1) + direction(1) + sequence(1) + fastwalk_key(4)
    """
    pw = PacketWriter(0x02)
    pw.write_byte(direction & 0xFF)
    pw.write_byte(sequence & 0xFF)
    pw.write_uint32(fastwalk_key)
    return pw.data


def build_war_mode(war: bool) -> bytes:
    """0x72 WarMode - 5 bytes."""
    pw = PacketWriter(0x72)
    pw.write_byte(1 if war else 0)
    pw.write_bytes(b"\x00\x32\x00")  # padding
    return pw.data


def build_single_click(serial: int) -> bytes:
    """0x09 SingleClick - 5 bytes."""
    pw = PacketWriter(0x09)
    pw.write_uint32(serial)
    return pw.data


def build_client_version(version: str = "7.0.23.1") -> bytes:
    """0xBD ClientVersion - variable length."""
    pw = PacketWriter(0xBD)
    pw.write_uint16(0)  # placeholder
    encoded = version.encode("ascii") + b"\x00"
    pw.write_bytes(encoded)
    pw.patch_length()
    return pw.data
