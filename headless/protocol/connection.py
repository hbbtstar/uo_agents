"""Async TCP connection with Huffman decompression and packet framing."""

import asyncio
import logging
import struct

from .huffman import HuffmanDecompressor
from .packets_table import get_packet_length

log = logging.getLogger(__name__)

# Maximum decompressed buffer before we consider it an error
MAX_BUFFER = 1024 * 1024  # 1 MB


class UOConnection:
    """Async TCP connection to a UO server.

    Handles:
    - Raw TCP send/receive via asyncio streams
    - Optional Huffman decompression (server→client, enabled after GameLogin)
    - Packet framing using the packet size table
    """

    def __init__(self):
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._huffman = HuffmanDecompressor()
        self._compression_enabled = False
        self._recv_buf = bytearray()
        self._connected = False

    @property
    def connected(self) -> bool:
        return self._connected

    async def connect(self, host: str, port: int):
        """Open TCP connection to the server."""
        log.info("Connecting to %s:%d", host, port)
        self._reader, self._writer = await asyncio.open_connection(host, port)
        self._huffman.reset()
        self._recv_buf.clear()
        self._connected = True
        log.info("Connected to %s:%d", host, port)

    async def disconnect(self):
        """Close the TCP connection."""
        if self._writer:
            try:
                self._writer.close()
                await self._writer.wait_closed()
            except Exception:
                pass
        self._connected = False
        self._reader = None
        self._writer = None
        self._recv_buf.clear()
        log.info("Disconnected")

    def enable_compression(self):
        """Enable Huffman decompression for incoming data."""
        log.info("Enabling Huffman decompression")
        self._compression_enabled = True
        self._huffman.reset()

    async def send(self, data: bytes):
        """Send raw packet bytes to the server (never compressed)."""
        if not self._writer:
            raise ConnectionError("Not connected")
        self._writer.write(data)
        await self._writer.drain()

    async def recv_packet(self) -> bytes | None:
        """Receive and frame one complete UO packet.

        Returns the full packet bytes (including packet ID and length header
        for variable packets), or None if the connection is closed.
        """
        while True:
            # Try to extract a complete packet from the buffer
            packet = self._try_frame_packet()
            if packet is not None:
                return packet

            # Need more data
            try:
                raw = await self._reader.read(4096)
            except (ConnectionError, OSError):
                self._connected = False
                return None

            if not raw:
                self._connected = False
                return None

            if self._compression_enabled:
                self._huffman.decompress(raw, self._recv_buf, 65536)
            else:
                self._recv_buf.extend(raw)

            if len(self._recv_buf) > MAX_BUFFER:
                log.error("Receive buffer overflow (%d bytes), disconnecting",
                          len(self._recv_buf))
                await self.disconnect()
                return None

    def _try_frame_packet(self) -> bytes | None:
        """Try to extract one complete packet from _recv_buf."""
        if not self._recv_buf:
            return None

        packet_id = self._recv_buf[0]
        expected = get_packet_length(packet_id)

        if expected > 0:
            # Fixed-length packet
            if len(self._recv_buf) >= expected:
                packet = bytes(self._recv_buf[:expected])
                del self._recv_buf[:expected]
                return packet
            return None  # need more data

        if expected == -1:
            # Variable-length: length at bytes [1:3]
            if len(self._recv_buf) < 3:
                return None  # need length header
            length = struct.unpack_from(">H", self._recv_buf, 1)[0]
            if length < 3:
                log.warning("Invalid variable packet length %d for 0x%02X, skipping byte",
                            length, packet_id)
                del self._recv_buf[0]
                return None
            if len(self._recv_buf) >= length:
                packet = bytes(self._recv_buf[:length])
                del self._recv_buf[:length]
                return packet
            return None  # need more data

        # Unknown packet - skip this byte
        log.warning("Unknown packet ID 0x%02X, skipping", packet_id)
        del self._recv_buf[0]
        return None
