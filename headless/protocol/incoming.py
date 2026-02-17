"""Server→client incoming packet parsers and dispatch.

Handles ~25 key packet types to maintain the GameWorld state.
"""

import logging
import time

from .packet_reader import PacketReader
from ..world.state import GameWorld

log = logging.getLogger(__name__)


def dispatch_packet(data: bytes, world: GameWorld):
    """Route an incoming packet to the appropriate handler."""
    if not data:
        return

    pid = data[0]
    handler = _HANDLERS.get(pid)
    if handler:
        try:
            handler(data, world)
        except Exception as e:
            log.warning("Error handling packet 0x%02X: %s", pid, e)
    else:
        pass  # silently ignore unhandled packets


# ---- Login-related (handled by login.py, but we catch leftovers) ----

def _handle_login_confirm(data: bytes, world: GameWorld):
    """0x1B LoginConfirm - 37 bytes."""
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    r.skip(4)
    body = r.read_uint16()
    x = r.read_uint16()
    y = r.read_uint16()
    z = r.read_int16()
    direction = r.read_byte()

    world.player.serial = serial
    world.player.body_id = body
    world.player.x = x
    world.player.y = y
    world.player.z = z
    world.player.direction = direction
    log.debug("LoginConfirm: serial=0x%08X pos=(%d,%d,%d)", serial, x, y, z)


def _handle_login_complete(data: bytes, world: GameWorld):
    """0x55 LoginComplete - 1 byte."""
    log.debug("LoginComplete")


# ---- Mobile packets ----

def _handle_mobile_incoming(data: bytes, world: GameWorld):
    """0x78 MobileIncoming - variable length.

    Packet: id(1) + length(2) + serial(4) + body(2) + x(2) + y(2) + z(1)
            + direction(1) + hue(2) + flags(1) + notoriety(1) + [equipment...]
    """
    r = PacketReader(data)
    r.skip(1)  # id
    length = r.read_uint16()
    serial = r.read_uint32()
    body = r.read_uint16()
    x = r.read_uint16()
    y = r.read_uint16()
    z = r.read_byte()
    # Sign-extend z
    if z > 127:
        z -= 256
    direction = r.read_byte()
    hue = r.read_uint16()
    flags = r.read_byte()
    notoriety = r.read_byte()

    if serial == world.player.serial:
        world.player.x = x
        world.player.y = y
        world.player.z = z
        world.player.direction = direction
        world.player.body_id = body
    else:
        world.update_mobile(serial, body_id=body, x=x, y=y, z=z,
                            direction=direction, hue=hue, notoriety=notoriety)

    # Parse equipment items
    while r.remaining >= 4:
        item_serial = r.read_uint32()
        if item_serial == 0:
            break
        item_id = r.read_uint16()
        layer = r.read_byte()
        item_hue = 0
        if item_id & 0x8000:
            item_id &= 0x7FFF
            item_hue = r.read_uint16()
        world.update_item(item_serial, item_id=item_id, layer=layer,
                          container=serial, hue=item_hue)


def _handle_mobile_moving(data: bytes, world: GameWorld):
    """0x77 MobileMoving - 17 bytes.

    id(1) + serial(4) + body(2) + x(2) + y(2) + z(1) + direction(1)
    + hue(2) + flags(1) + notoriety(1)
    """
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    body = r.read_uint16()
    x = r.read_uint16()
    y = r.read_uint16()
    z = r.read_byte()
    if z > 127:
        z -= 256
    direction = r.read_byte()
    hue = r.read_uint16()
    flags = r.read_byte()
    notoriety = r.read_byte()

    if serial == world.player.serial:
        world.player.x = x
        world.player.y = y
        world.player.z = z
        world.player.direction = direction
    else:
        world.update_mobile(serial, body_id=body, x=x, y=y, z=z,
                            direction=direction, hue=hue, notoriety=notoriety)


def _handle_mobile_update(data: bytes, world: GameWorld):
    """0x20 MobileUpdate - 19 bytes.

    id(1) + serial(4) + body(2) + unknown(1) + hue(2) + flags(1)
    + x(2) + y(2) + unknown(2) + direction(1) + z(1)
    """
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    body = r.read_uint16()
    r.skip(1)  # unknown
    hue = r.read_uint16()
    flags = r.read_byte()
    x = r.read_uint16()
    y = r.read_uint16()
    r.skip(2)  # unknown
    direction = r.read_byte()
    z = r.read_byte()
    if z > 127:
        z -= 256

    if serial == world.player.serial:
        world.player.x = x
        world.player.y = y
        world.player.z = z
        world.player.direction = direction
        world.player.body_id = body
    else:
        world.update_mobile(serial, body_id=body, x=x, y=y, z=z,
                            direction=direction, hue=hue)


def _handle_remove_entity(data: bytes, world: GameWorld):
    """0x1D RemoveEntity - 5 bytes."""
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    world.remove_entity(serial)


# ---- Stat updates ----

def _handle_update_hits(data: bytes, world: GameWorld):
    """0xA1 UpdateHits - 9 bytes.

    id(1) + serial(4) + hits_max(2) + hits(2)
    """
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    hits_max = r.read_uint16()
    hits = r.read_uint16()

    if serial == world.player.serial:
        world.player.hits_max = hits_max
        world.player.hits = hits
    elif serial in world.mobiles:
        world.mobiles[serial].hits_max = hits_max
        world.mobiles[serial].hits = hits


def _handle_update_mana(data: bytes, world: GameWorld):
    """0xA2 UpdateMana - 9 bytes."""
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    mana_max = r.read_uint16()
    mana = r.read_uint16()

    if serial == world.player.serial:
        world.player.mana_max = mana_max
        world.player.mana = mana
    elif serial in world.mobiles:
        world.mobiles[serial].mana_max = mana_max
        world.mobiles[serial].mana = mana


def _handle_update_stamina(data: bytes, world: GameWorld):
    """0xA3 UpdateStamina - 9 bytes."""
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    stam_max = r.read_uint16()
    stam = r.read_uint16()

    if serial == world.player.serial:
        world.player.stamina_max = stam_max
        world.player.stamina = stam
    elif serial in world.mobiles:
        world.mobiles[serial].stamina_max = stam_max
        world.mobiles[serial].stamina = stam


def _handle_status_bar(data: bytes, world: GameWorld):
    """0x11 StatusBar - variable length.

    Full status bar including stats, gold, weight, etc.
    """
    r = PacketReader(data)
    r.skip(1)  # id
    length = r.read_uint16()
    serial = r.read_uint32()

    if serial != world.player.serial:
        # We only care about our own full status
        name = r.read_ascii(30)
        if serial in world.mobiles:
            world.mobiles[serial].name = name
        return

    world.player.name = r.read_ascii(30)
    world.player.hits = r.read_uint16()
    world.player.hits_max = r.read_uint16()

    r.skip(1)  # allow name change
    if r.remaining < 1:
        return

    flag = r.read_byte()

    # Basic stats (flag >= 1)
    if r.remaining < 14:
        return
    r.skip(1)  # gender
    world.player.str_val = r.read_uint16()
    world.player.dex_val = r.read_uint16()
    world.player.int_val = r.read_uint16()
    world.player.stamina = r.read_uint16()
    world.player.stamina_max = r.read_uint16()
    world.player.mana = r.read_uint16()
    world.player.mana_max = r.read_uint16()

    if r.remaining < 4:
        return
    world.player.gold = r.read_uint32()

    if r.remaining < 2:
        return
    r.skip(2)  # armor rating

    if r.remaining < 2:
        return
    world.player.weight = r.read_uint16()

    # Extended status (flag >= 5)
    if flag >= 5 and r.remaining >= 2:
        world.player.max_weight = r.read_uint16()


# ---- Item packets ----

def _handle_world_item(data: bytes, world: GameWorld):
    """0x1A WorldItem - variable length (pre-HS format)."""
    r = PacketReader(data)
    r.skip(1)  # id
    length = r.read_uint16()
    serial = r.read_uint32()
    item_id = r.read_uint16()

    amount = 0
    if serial & 0x80000000:
        serial &= 0x7FFFFFFF
        amount = r.read_uint16()

    if item_id & 0x8000:
        item_id &= 0x7FFF
        item_id += r.read_byte()  # offset

    x = r.read_uint16()
    y = r.read_uint16()

    direction = 0
    if x & 0x8000:
        x &= 0x7FFF
        direction = r.read_byte()

    z = r.read_byte()
    if z > 127:
        z -= 256

    hue = 0
    if y & 0x8000:
        y &= 0x7FFF
        hue = r.read_uint16()

    # Flag byte
    if y & 0x4000:
        y &= 0x3FFF
        r.skip(1)  # flags

    world.update_item(serial, item_id=item_id, x=x, y=y, z=z,
                      amount=amount, hue=hue)


def _handle_world_item_hs(data: bytes, world: GameWorld):
    """0xF3 WorldItemHS - 26 bytes (High Seas format).

    id(1) + unknown(2) + data_type(1) + serial(4) + item_id(2) + direction(1)
    + amount(2) + amount2(2) + x(2) + y(2) + z(1) + layer(1) + hue(2) + flags(1)
    + unknown(2)
    """
    r = PacketReader(data)
    r.skip(1)  # id
    r.skip(2)  # unknown
    data_type = r.read_byte()
    serial = r.read_uint32()
    item_id = r.read_uint16()
    direction = r.read_byte()
    amount = r.read_uint16()
    r.skip(2)  # amount2
    x = r.read_uint16()
    y = r.read_uint16()
    z = r.read_byte()
    if z > 127:
        z -= 256
    layer = r.read_byte()
    hue = r.read_uint16()
    flags = r.read_byte()

    if data_type == 0x00:
        # Item
        world.update_item(serial, item_id=item_id, x=x, y=y, z=z,
                          amount=amount, hue=hue, layer=layer)
    elif data_type == 0x02:
        # Multi/house - treat as item for now
        world.update_item(serial, item_id=item_id, x=x, y=y, z=z, hue=hue)


def _handle_container_content(data: bytes, world: GameWorld):
    """0x3C ContainerContent - variable length.

    id(1) + length(2) + count(2) + [per item: serial(4) + item_id(2) + unknown(1)
    + amount(2) + x(2) + y(2) + grid_index(1) + container(4) + hue(2)]
    """
    r = PacketReader(data)
    r.skip(1)  # id
    length = r.read_uint16()
    count = r.read_uint16()

    for _ in range(count):
        if r.remaining < 20:
            break
        serial = r.read_uint32()
        item_id = r.read_uint16()
        r.skip(1)  # unknown
        amount = r.read_uint16()
        x = r.read_uint16()
        y = r.read_uint16()
        grid_idx = r.read_byte()
        container = r.read_uint32()
        hue = r.read_uint16()

        world.update_item(serial, item_id=item_id, amount=amount,
                          x=x, y=y, container=container, hue=hue)


def _handle_container_update(data: bytes, world: GameWorld):
    """0x25 ContainerUpdate - 21 bytes (post-6.0.1.7).

    id(1) + serial(4) + item_id(2) + unknown(1) + amount(2) + x(2) + y(2)
    + grid_index(1) + container(4) + hue(2)
    """
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    item_id = r.read_uint16()
    r.skip(1)  # unknown
    amount = r.read_uint16()
    x = r.read_uint16()
    y = r.read_uint16()
    r.skip(1)  # grid index
    container = r.read_uint32()
    hue = r.read_uint16()

    world.update_item(serial, item_id=item_id, amount=amount,
                      x=x, y=y, container=container, hue=hue)


# ---- Combat packets ----

def _handle_damage(data: bytes, world: GameWorld):
    """0x0B Damage - 7 bytes (post-5.0.0a).

    id(1) + serial(4) + damage(2)
    """
    r = PacketReader(data)
    r.skip(1)
    serial = r.read_uint32()
    damage = r.read_uint16()

    if serial == world.player.serial:
        world.last_damage_time = time.time()
        world.in_combat = True

    log.debug("Damage: 0x%08X took %d damage", serial, damage)


def _handle_death(data: bytes, world: GameWorld):
    """0x2C Death - 2 bytes."""
    r = PacketReader(data)
    r.skip(1)
    dead_serial = r.read_byte()  # 0=alive, 1=dead (referring to player)

    if dead_serial:
        world.player.is_dead = True
        log.info("Player died")


def _handle_target_request(data: bytes, world: GameWorld):
    """0x6C TargetRequest - 19 bytes.

    id(1) + type(1) + cursor_id(4) + cursor_type(1) + ...
    We just log this for now; targeting requires a response.
    """
    log.debug("TargetRequest received (ignoring)")


# ---- Chat packets ----

def _handle_ascii_message(data: bytes, world: GameWorld):
    """0x1C AsciiMessage - variable length.

    id(1) + length(2) + serial(4) + graphic(2) + type(1) + hue(2) + font(2)
    + name(30) + text(null-terminated)
    """
    r = PacketReader(data)
    r.skip(1)
    length = r.read_uint16()
    serial = r.read_uint32()
    graphic = r.read_uint16()
    msg_type = r.read_byte()
    hue = r.read_uint16()
    font = r.read_uint16()
    name = r.read_ascii(30)
    # Rest is null-terminated ASCII text
    text_bytes = data[44:]  # after the fixed header
    text = text_bytes.split(b"\x00", 1)[0].decode("ascii", errors="replace")

    if text:
        world.add_chat(name, text)
        log.debug("Chat [%s]: %s", name, text[:80])


def _handle_unicode_message(data: bytes, world: GameWorld):
    """0xAE UnicodeMessage - variable length.

    id(1) + length(2) + serial(4) + graphic(2) + type(1) + hue(2) + font(2)
    + lang(4) + name(30) + text(null-terminated UTF-16-BE)
    """
    r = PacketReader(data)
    r.skip(1)
    length = r.read_uint16()
    serial = r.read_uint32()
    graphic = r.read_uint16()
    msg_type = r.read_byte()
    hue = r.read_uint16()
    font = r.read_uint16()
    lang = r.read_ascii(4)
    name = r.read_ascii(30)
    text = r.read_unicode_be_null()

    if text:
        world.add_chat(name, text)
        log.debug("UChat [%s]: %s", name, text[:80])


# ---- Movement packets ----

def _handle_movement_ack(data: bytes, world: GameWorld):
    """0x22 MovementAck - 3 bytes.

    id(1) + sequence(1) + notoriety(1)
    """
    r = PacketReader(data)
    r.skip(1)
    sequence = r.read_byte()
    notoriety = r.read_byte()

    if world.player.move_pending > 0:
        world.player.move_pending -= 1


def _handle_movement_rejected(data: bytes, world: GameWorld):
    """0x21 MovementRejected - 8 bytes.

    id(1) + sequence(1) + x(2) + y(2) + direction(1) + z(1)
    """
    r = PacketReader(data)
    r.skip(1)
    sequence = r.read_byte()
    x = r.read_uint16()
    y = r.read_uint16()
    direction = r.read_byte()
    z = r.read_byte()
    if z > 127:
        z -= 256

    # Snap player back to server-authoritative position
    world.player.x = x
    world.player.y = y
    world.player.z = z
    world.player.direction = direction
    world.player.move_pending = 0
    world.player.move_sequence = (sequence + 1) & 0xFF

    log.debug("Movement rejected, snapped to (%d,%d,%d)", x, y, z)


# ---- Dispatch table ----

_HANDLERS = {
    # Login
    0x1B: _handle_login_confirm,
    0x55: _handle_login_complete,
    # Mobile
    0x78: _handle_mobile_incoming,
    0x77: _handle_mobile_moving,
    0x20: _handle_mobile_update,
    0x1D: _handle_remove_entity,
    # Stats
    0xA1: _handle_update_hits,
    0xA2: _handle_update_mana,
    0xA3: _handle_update_stamina,
    0x11: _handle_status_bar,
    # Items
    0x1A: _handle_world_item,
    0xF3: _handle_world_item_hs,
    0x3C: _handle_container_content,
    0x25: _handle_container_update,
    # Combat
    0x0B: _handle_damage,
    0x2C: _handle_death,
    0x6C: _handle_target_request,
    # Chat
    0x1C: _handle_ascii_message,
    0xAE: _handle_unicode_message,
    # Movement
    0x22: _handle_movement_ack,
    0x21: _handle_movement_rejected,
}
