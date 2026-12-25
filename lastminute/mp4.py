"""Sets what a player shows of an MP4 file (its "edit list"), so that a clip can
start between two keyframes without encoding it again."""
import struct


def _boxes(data, pos, end):
    """(type, start of the box, start of its content, end)"""
    while pos + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, pos)
        head = 8
        if size == 1:
            size, head = struct.unpack_from(">Q", data, pos + 8)[0], 16
        elif size == 0:
            size = end - pos
        if size < head:
            raise ValueError("damaged MP4 file")
        yield kind, pos, pos + head, pos + size
        pos += size


def _find(data, box, *path):
    for kind in path:
        box = next((b for b in _boxes(data, box[2], box[3]) if b[0] == kind), None)
        if box is None:
            return None
    return box


def _put(data, pos, long, value):
    struct.pack_into(">Q" if long else ">I", data, pos, value)


def trim(path, skip, length):
    """skip: {b"vide": seconds to hide at the start, b"soun": ...}, length: seconds to show"""
    with open(path, "r+b") as f:
        pos, size = 0, f.seek(0, 2)
        while pos < size:                       # find moov without reading the pictures
            f.seek(pos)
            head = f.read(16)
            n, kind = struct.unpack_from(">I4s", head)
            n = struct.unpack_from(">Q", head, 8)[0] if n == 1 else n or size - pos
            if kind == b"moov":
                break
            if n < 8:
                raise ValueError("damaged MP4 file")
            pos += n
        else:
            raise ValueError("MP4 file without index")
        f.seek(pos)
        data = bytearray(f.read(n))
        _trim(data, skip, length)
        f.seek(pos)
        f.write(data)


def _trim(data, skip, length):
    moov = next(_boxes(data, 0, len(data)))
    mvhd = _find(data, moov, b"mvhd")[2]
    long = data[mvhd] == 1
    scale = struct.unpack_from(">I", data, mvhd + (20 if long else 12))[0]
    shown = round(length * scale)
    _put(data, mvhd + (24 if long else 16), long, shown)
    for trak in [b for b in _boxes(data, moov[2], moov[3]) if b[0] == b"trak"]:
        hdlr = _find(data, trak, b"mdia", b"hdlr")[2]
        hidden = skip.get(bytes(data[hdlr + 8:hdlr + 12]))
        elst = _find(data, trak, b"edts", b"elst")
        if hidden is None or elst is None:
            raise ValueError("MP4 file without edit list")
        mdhd = _find(data, trak, b"mdia", b"mdhd")[2]
        media = struct.unpack_from(">I", data, mdhd + (20 if data[mdhd] == 1 else 12))[0]
        tkhd = _find(data, trak, b"tkhd")[2]
        _put(data, tkhd + (28 if data[tkhd] == 1 else 20), data[tkhd] == 1, shown)
        # one entry; a second one (a pause before the track) becomes free space
        _, box, body, end = elst
        wide = data[body] == 1
        entry = struct.pack(">QqI" if wide else ">IiI", shown, max(0, round(hidden * media)), 0x10000)
        new = body + 8 + len(entry)
        if new > end:
            raise ValueError("MP4 file without edit list")
        struct.pack_into(">I", data, body + 4, 1)
        data[body + 8:new] = entry
        if end - new >= 8:
            struct.pack_into(">I", data, box, new - box)
            struct.pack_into(">I4s", data, new, end - new, b"free")
