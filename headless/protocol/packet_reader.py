"""Big-endian binary reader for UO protocol packets."""

import struct


class PacketReader:
    """Reads big-endian fields from a bytes buffer."""

    __slots__ = ("_data", "_pos")

    def __init__(self, data: bytes):
        self._data = data
        self._pos = 0

    @property
    def position(self) -> int:
        return self._pos

    @position.setter
    def position(self, value: int):
        self._pos = value

    @property
    def remaining(self) -> int:
        return len(self._data) - self._pos

    @property
    def size(self) -> int:
        return len(self._data)

    def read_byte(self) -> int:
        val = self._data[self._pos]
        self._pos += 1
        return val

    def read_bool(self) -> bool:
        return self.read_byte() != 0

    def read_int16(self) -> int:
        val = struct.unpack_from(">h", self._data, self._pos)[0]
        self._pos += 2
        return val

    def read_uint16(self) -> int:
        val = struct.unpack_from(">H", self._data, self._pos)[0]
        self._pos += 2
        return val

    def read_int32(self) -> int:
        val = struct.unpack_from(">i", self._data, self._pos)[0]
        self._pos += 4
        return val

    def read_uint32(self) -> int:
        val = struct.unpack_from(">I", self._data, self._pos)[0]
        self._pos += 4
        return val

    def read_bytes(self, count: int) -> bytes:
        val = self._data[self._pos:self._pos + count]
        self._pos += count
        return val

    def read_ascii(self, length: int) -> str:
        """Read a fixed-length ASCII string, stripping null padding."""
        raw = self._data[self._pos:self._pos + length]
        self._pos += length
        return raw.split(b"\x00", 1)[0].decode("ascii", errors="replace")

    def read_unicode_le(self, length: int) -> str:
        """Read a fixed-length little-endian UTF-16 string."""
        raw = self._data[self._pos:self._pos + length * 2]
        self._pos += length * 2
        # Find null terminator (2-byte pairs)
        text = raw.decode("utf-16-le", errors="replace")
        return text.split("\x00", 1)[0]

    def read_unicode_be(self, length: int) -> str:
        """Read a fixed-length big-endian UTF-16 string."""
        raw = self._data[self._pos:self._pos + length * 2]
        self._pos += length * 2
        text = raw.decode("utf-16-be", errors="replace")
        return text.split("\x00", 1)[0]

    def read_unicode_be_null(self) -> str:
        """Read a null-terminated big-endian UTF-16 string."""
        start = self._pos
        while self._pos + 1 < len(self._data):
            if self._data[self._pos] == 0 and self._data[self._pos + 1] == 0:
                text = self._data[start:self._pos].decode("utf-16-be", errors="replace")
                self._pos += 2  # skip null terminator
                return text
            self._pos += 2
        # No terminator found, return what we have
        text = self._data[start:self._pos].decode("utf-16-be", errors="replace")
        return text

    def skip(self, count: int):
        self._pos += count
