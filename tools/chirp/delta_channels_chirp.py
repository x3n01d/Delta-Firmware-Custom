# CHIRP external driver for the Delta Multiboot channel bridge.
# Load through CHIRP: Help > Enable Developer Functions, File > Load Module.
from __future__ import print_function

import struct

from chirp import chirp_common, directory, errors, memmap
from chirp.settings import (
    RadioSetting,
    RadioSettingGroup,
    RadioSettingValueBoolean,
    RadioSettingValueList,
)

CHANNELS = 200
CHANNEL_SIZE = 16
MAX_TRANSFER = 120
IMAGE_SIZE = 0xEC80
CHANNEL_DATA = 0x0000
CHANNEL_ATTRIBUTES = 0x2000
CHANNEL_NAMES = 0xE000
SESSION_TOKEN = 0x6457396A
XOR_KEY = bytes((0x16, 0x6C, 0x14, 0xE6, 0x2E, 0x91, 0x0D, 0x40,
                 0x21, 0x35, 0xD5, 0x40, 0x13, 0x03, 0xE9, 0x80))

# These indexes must match DCS_Options in the firmware's dcs.c.
_DCS_ENCODED = (
    0x013,0x015,0x016,0x019,0x01A,0x01E,0x023,0x027,0x029,0x02B,0x02C,0x035,
    0x039,0x03A,0x03B,0x03C,0x04C,0x04D,0x04E,0x052,0x055,0x059,0x05A,0x05C,
    0x063,0x065,0x06A,0x06D,0x06E,0x072,0x075,0x07A,0x07C,0x085,0x08A,0x093,
    0x095,0x096,0x0A3,0x0A4,0x0A5,0x0A6,0x0A9,0x0AA,0x0AD,0x0B1,0x0B3,0x0B5,
    0x0B6,0x0B9,0x0BC,0x0C6,0x0C9,0x0CD,0x0D5,0x0D9,0x0DA,0x0E3,0x0E6,0x0E9,
    0x0EE,0x0F4,0x0F5,0x0F9,0x109,0x10A,0x10B,0x113,0x119,0x11A,0x125,0x126,
    0x12A,0x12C,0x12D,0x132,0x134,0x135,0x136,0x143,0x146,0x14E,0x153,0x156,
    0x15A,0x166,0x175,0x186,0x18A,0x194,0x197,0x199,0x19A,0x1AC,0x1B2,0x1B4,
    0x1C3,0x1CA,0x1D3,0x1D9,0x1DA,0x1DC,0x1E3,0x1EC,
)
_DCS_CODES = tuple(int(format(code, "o")) for code in _DCS_ENCODED)
_STEP_KHZ = (2.5, 5.0, 6.25, 10.0, 12.5, 25.0, 8.33)
_POWER_LEVELS = (
    chirp_common.PowerLevel("Low"),
    chirp_common.PowerLevel("Med"),
    chirp_common.PowerLevel("High"),
)
_PTT_IDS = ("off", "BOT", "EOT", "BOTH", "APOLLO")
_SCRAMBLERS = ("off", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10")
_SCANLISTS = ("None", "1", "2", "1+2", "3", "1+3", "2+3", "1+2+3")


def _crc16_xmodem(data):
    crc = 0
    for byte in bytearray(data):
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ 0x1021) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc


def _xor(data):
    return bytes(value ^ XOR_KEY[i % len(XOR_KEY)]
                 for i, value in enumerate(bytearray(data)))


def _name_from_raw(raw):
    end = len(raw)
    for i, value in enumerate(bytearray(raw)):
        if value in (0x00, 0xFF):
            end = i
            break
    return raw[:end].decode("ascii", "replace").rstrip()


def _tone_index(tone):
    tenths = int(round(float(tone) * 10))
    values = [int(round(value * 10)) for value in chirp_common.TONES]
    if tenths not in values:
        raise errors.InvalidValueError("Unsupported CTCSS tone: %s" % tone)
    return values.index(tenths)


def _encode_code(mode, value, polarity):
    if mode == "Tone":
        return 1, _tone_index(value)
    if mode == "DTCS":
        try:
            index = _DCS_CODES.index(int(value))
        except ValueError:
            raise errors.InvalidValueError("Unsupported DCS code: %s" % value)
        return (3 if polarity == "R" else 2), index
    return 0, 0


def _decode_code(code_type, code):
    if code_type == 1 and code < len(chirp_common.TONES):
        return "Tone", chirp_common.TONES[code]
    if code_type in (2, 3) and code < len(_DCS_CODES):
        return "DTCS", _DCS_CODES[code]
    return "", None


@directory.register
class DeltaMultibootChannelRadio(chirp_common.CloneModeRadio):
    """Read/write 200 channel slots in the active Delta Multiboot profile."""
    VENDOR = "Delta Multiboot"
    MODEL = "UV-K5 Channel Programmer"
    BAUD_RATE = 38400
    NEEDS_COMPAT_SERIAL = False
    _memsize = IMAGE_SIZE

    @classmethod
    def match_model(cls, data):
        return False

    def get_features(self):
        features = chirp_common.RadioFeatures()
        features.has_bank = False
        features.has_name = True
        features.has_rx_dtcs = True
        features.has_ctone = True
        features.has_cross = True
        features.has_tuning_step = True
        features.valid_name_length = 10
        features.valid_characters = chirp_common.CHARSET_ASCII
        features.memory_bounds = (1, CHANNELS)
        features.valid_modes = ["FM", "NFM", "AM", "NAM"]
        features.valid_duplexes = ["", "+", "-"]
        features.valid_tuning_steps = list(_STEP_KHZ)
        features.valid_tmodes = ["", "Tone", "TSQL", "DTCS", "Cross"]
        features.valid_cross_modes = list(chirp_common.CROSS_MODES)
        features.valid_tones = list(chirp_common.TONES)
        features.valid_dtcs_codes = list(_DCS_CODES)
        features.valid_dtcs_pols = ["N", "R"]
        features.valid_power_levels = list(_POWER_LEVELS)
        return features

    def _read_exact(self, count):
        data = bytearray()
        while len(data) < count:
            chunk = self.pipe.read(count - len(data))
            if not chunk:
                raise errors.RadioError("No reply from the radio; check power, cable, and firmware")
            data.extend(chunk)
        return bytes(data)

    def _receive_packet(self):
        # Find the 0xABCD packet marker; ignore any boot banner before it.
        marker = bytearray()
        while True:
            marker.extend(self._read_exact(1))
            if len(marker) > 2:
                del marker[:-2]
            if marker == b"\xAB\xCD":
                break
        packet_size = struct.unpack("<H", self._read_exact(2))[0]
        if packet_size < 4 or packet_size > 144:
            raise errors.RadioError("Invalid response packet size: %d" % packet_size)
        encrypted = self._read_exact(packet_size)
        footer = self._read_exact(4)
        if footer[2:] != b"\xDC\xBA":
            raise errors.RadioError("Invalid response packet footer")
        reply = _xor(encrypted)
        if len(reply) < 4:
            raise errors.RadioError("Short response packet")
        command, payload_size = struct.unpack("<HH", reply[:4])
        if payload_size + 4 > len(reply):
            raise errors.RadioError("Incomplete response payload")
        return command, reply[4:4 + payload_size]

    def _command(self, command, payload=b""):
        # Outer length covers command header + payload. CRC bytes are carried
        # on the wire but intentionally excluded from this length field.
        command_data = struct.pack("<HH", command, len(payload)) + payload
        crc = struct.pack("<H", _crc16_xmodem(command_data))
        wire_body = _xor(command_data + crc)
        if len(command_data) > 255:
            raise errors.RadioError("Command exceeds the radio protocol limit")
        frame = (struct.pack(">HBB", 0xABCD, len(command_data), 0) +
                 wire_body + struct.pack(">H", 0xDCBA))
        try:
            self.pipe.write(frame)
            self.pipe.flush()
        except Exception as exc:
            raise errors.RadioError("Could not write to the radio: %s" % exc)
        return self._receive_packet()

    def _bridge_read(self, address, length):
        output = bytearray()
        for position in range(0, length, MAX_TRANSFER):
            count = min(MAX_TRANSFER, length - position)
            offset = address + position
            request = struct.pack("<HBBI", offset, count, 0, SESSION_TOKEN)
            reply_id, data = self._command(0x0540, request)
            if reply_id != 0x0541 or len(data) != count + 4:
                raise errors.RadioError("Channel read failed at 0x%04X" % offset)
            returned_offset, returned_count = struct.unpack("<HB", data[:3])
            if returned_offset != offset or returned_count != count:
                raise errors.RadioError("Radio returned the wrong channel block")
            output.extend(data[4:])
        return bytes(output)

    def _bridge_write(self, address, data):
        for position in range(0, len(data), MAX_TRANSFER):
            chunk = data[position:position + MAX_TRANSFER]
            offset = address + position
            request = struct.pack("<HBBI", offset, len(chunk), 0, SESSION_TOKEN) + chunk
            reply_id, payload = self._command(0x0542, request)
            if reply_id != 0x0543 or len(payload) < 2:
                raise errors.RadioError("Channel write failed at 0x%04X" % offset)
            if struct.unpack("<H", payload[:2])[0] != offset:
                raise errors.RadioError("Radio acknowledged the wrong channel block")

    def sync_in(self):
        self.pipe.timeout = 0.5
        reply_id, _ = self._command(0x0514, struct.pack("<I", SESSION_TOKEN))
        if reply_id != 0x0515:
            raise errors.RadioError("Radio did not identify as Delta Multiboot")
        records = self._bridge_read(CHANNEL_DATA, CHANNELS * CHANNEL_SIZE)
        attributes = self._bridge_read(CHANNEL_ATTRIBUTES, CHANNELS)
        names = self._bridge_read(CHANNEL_NAMES, CHANNELS * CHANNEL_SIZE)
        image = bytearray(b"\xFF" * IMAGE_SIZE)
        image[CHANNEL_DATA:CHANNEL_DATA + len(records)] = records
        image[CHANNEL_ATTRIBUTES:CHANNEL_ATTRIBUTES + len(attributes)] = attributes
        image[CHANNEL_NAMES:CHANNEL_NAMES + len(names)] = names
        self._mmap = memmap.MemoryMapBytes(bytes(image))
        self.process_mmap()

    def sync_out(self):
        self.pipe.timeout = 0.5
        reply_id, _ = self._command(0x0514, struct.pack("<I", SESSION_TOKEN))
        if reply_id != 0x0515:
            raise errors.RadioError("Radio did not identify as Delta Multiboot")
        image = self._mmap.get_packed()
        self._bridge_write(CHANNEL_DATA, image[CHANNEL_DATA:CHANNEL_DATA + CHANNELS * CHANNEL_SIZE])
        self._bridge_write(CHANNEL_ATTRIBUTES, image[CHANNEL_ATTRIBUTES:CHANNEL_ATTRIBUTES + CHANNELS])
        self._bridge_write(CHANNEL_NAMES, image[CHANNEL_NAMES:CHANNEL_NAMES + CHANNELS * CHANNEL_SIZE])

    def process_mmap(self):
        pass

    def get_memory(self, number):
        if not 1 <= number <= CHANNELS:
            raise errors.InvalidMemoryLocation()
        index = number - 1
        image = self._mmap.get_packed()
        start = index * CHANNEL_SIZE
        raw = image[start:start + CHANNEL_SIZE]
        attr = image[CHANNEL_ATTRIBUTES + index]
        memory = chirp_common.Memory(number)
        frequency, offset = struct.unpack("<II", raw[:8])
        if attr == 0xFF or frequency in (0, 0xFFFFFFFF):
            memory.empty = True
            return memory

        memory.freq = frequency * 10
        direction = raw[11] & 0x0F
        memory.duplex = "+" if direction == 1 else "-" if direction == 2 else ""
        memory.offset = offset * 10 if direction in (1, 2) else 0
        modulation = (raw[11] >> 4) & 0x0F
        narrow = (raw[12] >> 1) & 1
        memory.mode = "AM" if modulation == 1 and not narrow else (
            "NAM" if modulation == 1 else "NFM" if narrow else "FM")
        step = raw[14]
        memory.tuning_step = _STEP_KHZ[step] if step < len(_STEP_KHZ) else 2.5
        power = (raw[12] >> 2) & 0x07
        memory.power = _POWER_LEVELS[0] if power <= 5 else (
            _POWER_LEVELS[1] if power == 6 else _POWER_LEVELS[2])
        memory.name = _name_from_raw(image[CHANNEL_NAMES + index * CHANNEL_SIZE:
                                            CHANNEL_NAMES + index * CHANNEL_SIZE + 10])
        rx_type, tx_type = raw[10] & 0x0F, (raw[10] >> 4) & 0x0F
        rx_mode, rx_value = _decode_code(rx_type, raw[8])
        tx_mode, tx_value = _decode_code(tx_type, raw[9])
        rx_polarity = "R" if rx_type == 3 else "N"
        tx_polarity = "R" if tx_type == 3 else "N"
        chirp_common.split_tone_decode(
            memory,
            (tx_mode, tx_value, tx_polarity),
            (rx_mode, rx_value, rx_polarity),
        )
        self._read_extras(memory, raw, attr)
        return memory

    def _read_extras(self, memory, raw, attr):
        extras = RadioSettingGroup("extra", "Extra")
        extras.append(RadioSetting("bclo", "BCLO", RadioSettingValueBoolean(bool(raw[12] & 0x20))))
        extras.append(RadioSetting("freq_reverse", "FreqRev", RadioSettingValueBoolean(bool(raw[12] & 0x01))))
        extras.append(RadioSetting("dtmf_decode", "DTMF decode", RadioSettingValueBoolean(bool(raw[13] & 0x01))))
        ptt_id = (raw[13] >> 1) & 0x07
        if ptt_id >= len(_PTT_IDS):
            ptt_id = 0
        extras.append(RadioSetting("ptt_id", "PTTID", RadioSettingValueList(list(_PTT_IDS), current_index=ptt_id)))
        scramble = raw[15] & 0x0F
        if scramble >= len(_SCRAMBLERS):
            scramble = 0
        extras.append(RadioSetting("scramble", "Scrambler", RadioSettingValueList(list(_SCRAMBLERS), current_index=scramble)))
        scan_flags = (attr >> 5) & 0x07
        extras.append(RadioSetting("scanlists", "Scanlists", RadioSettingValueList(list(_SCANLISTS), current_index=scan_flags)))
        memory.extra = extras

    def set_memory(self, memory):
        number = memory.number
        if not 1 <= number <= CHANNELS:
            raise errors.InvalidMemoryLocation()
        index = number - 1
        image = bytearray(self._mmap.get_packed())
        start = index * CHANNEL_SIZE
        attr_index = CHANNEL_ATTRIBUTES + index
        name_start = CHANNEL_NAMES + index * CHANNEL_SIZE
        if memory.empty:
            image[start:start + CHANNEL_SIZE] = b"\x00" * CHANNEL_SIZE
            image[attr_index] = 0xFF
            image[name_start:name_start + CHANNEL_SIZE] = b"\x00" * CHANNEL_SIZE
            self._mmap = memmap.MemoryMapBytes(bytes(image))
            return

        raw = bytearray(image[start:start + CHANNEL_SIZE])
        if image[attr_index] == 0xFF or struct.unpack("<I", raw[:4])[0] in (0, 0xFFFFFFFF):
            raw = bytearray(CHANNEL_SIZE)
        raw[:4] = struct.pack("<I", int(round(memory.freq / 10)))
        if memory.duplex in ("+", "-"):
            raw[4:8] = struct.pack("<I", int(round(memory.offset / 10)))
            direction = 1 if memory.duplex == "+" else 2
        else:
            raw[4:8] = b"\x00" * 4
            direction = 0
        modulation = 1 if memory.mode in ("AM", "NAM") else 0
        raw[11] = direction | (modulation << 4)
        raw[12] = (raw[12] & ~0x02) | (0x02 if memory.mode in ("NFM", "NAM") else 0)
        raw[14] = _STEP_KHZ.index(memory.tuning_step) if memory.tuning_step in _STEP_KHZ else 0
        if str(memory.power) == "Med":
            power = 6
        elif str(memory.power) == "High":
            power = 7
        else:
            power = 1
        raw[12] = (raw[12] & ~0x1C) | (power << 2)

        tx_mode, tx_value, tx_polarity = "", None, "N"
        rx_mode, rx_value, rx_polarity = "", None, "N"
        (tx_mode, tx_value, tx_polarity), (rx_mode, rx_value, rx_polarity) = chirp_common.split_tone_encode(memory)
        tx_type, tx_code = _encode_code(tx_mode, tx_value, tx_polarity)
        rx_type, rx_code = _encode_code(rx_mode, rx_value, rx_polarity)
        raw[8], raw[9] = rx_code, tx_code
        raw[10] = rx_type | (tx_type << 4)

        new_attr = 0 if image[attr_index] == 0xFF else image[attr_index] & 0xF8
        image[attr_index] = (new_attr & 0xF8) | self._band_for(memory.freq)
        for setting in memory.extra:
            name = setting.get_name()
            value = setting.value.get_value()
            if name == "bclo":
                raw[12] = (raw[12] & ~0x20) | (0x20 if value else 0)
            elif name == "freq_reverse":
                raw[12] = (raw[12] & ~0x01) | (0x01 if value else 0)
            elif name == "dtmf_decode":
                raw[13] = (raw[13] & ~0x01) | (0x01 if value else 0)
            elif name == "ptt_id":
                ptt = _PTT_IDS.index(str(value)) if str(value) in _PTT_IDS else 0
                raw[13] = (raw[13] & ~0x0E) | (ptt << 1)
            elif name == "scramble":
                scramble = _SCRAMBLERS.index(str(value)) if str(value) in _SCRAMBLERS else 0
                raw[15] = (raw[15] & 0xF0) | scramble
            elif name == "scanlists":
                flags = _SCANLISTS.index(str(value)) if str(value) in _SCANLISTS else 0
                image[attr_index] = (image[attr_index] & 0x1F) | (flags << 5)

        image[start:start + CHANNEL_SIZE] = raw
        encoded_name = memory.name.encode("ascii", "replace")[:10]
        image[name_start:name_start + CHANNEL_SIZE] = encoded_name.ljust(CHANNEL_SIZE, b"\x00")
        self._mmap = memmap.MemoryMapBytes(bytes(image))

    @staticmethod
    def _band_for(frequency_hz):
        if frequency_hz < 108000000:
            return 0
        if frequency_hz < 137000000:
            return 1
        if frequency_hz < 174000000:
            return 2
        if frequency_hz < 350000000:
            return 3
        if frequency_hz < 400000000:
            return 4
        if frequency_hz < 470000000:
            return 5
        return 6
