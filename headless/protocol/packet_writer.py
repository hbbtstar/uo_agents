"""Big-endian binary writer for UO protocol packets."""

import struct


class PacketWriter:
    """Builds big-endian UO protocol packets."""

    __slots__ = ("_buf",)

    def __init__(self, packet_id: int):
        self._buf = bytearray([packet_id])

    @property
    def data(self) -> bytes:
        return bytes(self._buf)

    @property
    def size(self) -> int:
        return len(self._buf)

    def write_byte(self, value: int):
        self._buf.append(value & 0xFF)

    def write_bool(self, value: bool):
        self._buf.append(1 if value else 0)

    def write_int16(self, value: int):
        self._buf.extend(struct.pack(">h", value))

    def write_uint16(self, value: int):
        self._buf.extend(struct.pack(">H", value))

    def write_int32(self, value: int):
        self._buf.extend(struct.pack(">i", value))

    def write_uint32(self, value: int):
        self._buf.extend(struct.pack(">I", value))

    def write_bytes(self, data: bytes):
        self._buf.extend(data)

    def write_ascii_fixed(self, text: str, length: int):
        """Write a fixed-length null-padded ASCII string."""
        encoded = text.encode("ascii", errors="replace")[:length]
        self._buf.extend(encoded)
        self._buf.extend(b"\x00" * (length - len(encoded)))

    def write_unicode_be_null(self, text: str):
        """Write a null-terminated big-endian UTF-16 string."""
        self._buf.extend(text.encode("utf-16-be"))
        self._buf.extend(b"\x00\x00")

    def patch_length(self):
        """Patch bytes [1:3] with the total packet length (for variable-length packets)."""
        length = len(self._buf)
        struct.pack_into(">H", self._buf, 1, length)

    def pad_to(self, size: int):
        """Pad buffer with zeros to reach a fixed size."""
        if len(self._buf) < size:
            self._buf.extend(b"\x00" * (size - len(self._buf)))
