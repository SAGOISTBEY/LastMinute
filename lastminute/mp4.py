"""Sets what a player shows of an MP4 file (its "edit list"), so that a clip can
start between two keyframes without encoding it again."""
import struct


def _boxes(data, pos, end):
    """(type, start of the box, start of its content, end)"""
    while pos + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, pos)
        head = 8
        if size == 1:
            if pos + 16 > end:
                raise ValueError("damaged MP4 file")
            size, head = struct.unpack_from(">Q", data, pos + 8)[0], 16
        elif size == 0:
            size = end - pos
        if size < head or pos + size > end:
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
            if len(head) < 8:
                raise ValueError("damaged MP4 file")
            n, kind = struct.unpack_from(">I4s", head)
            head_len = 8
            if n == 1:
                if len(head) < 16:
                    raise ValueError("damaged MP4 file")
                n, head_len = struct.unpack_from(">Q", head, 8)[0], 16
            elif n == 0:
                n = size - pos
            if n < head_len or pos + n > size:
                raise ValueError("damaged MP4 file")
            if kind == b"moov":
                break
            pos += n
        else:
            raise ValueError("MP4 file without index")
        f.seek(pos)
        data = bytearray(f.read(n))
        if len(data) != n:
            raise ValueError("damaged MP4 file")
        _trim(data, skip, length)
        f.seek(pos)
        f.write(data)


def _trim(data, skip, length):
    moov = next(_boxes(data, 0, len(data)), None)
    mvhd_box = moov and _find(data, moov, b"mvhd")
    if mvhd_box is None:
        raise ValueError("damaged MP4 file")
    mvhd = mvhd_box[2]
    long = data[mvhd] == 1
    if mvhd + (32 if long else 20) > mvhd_box[3]:
        raise ValueError("damaged MP4 file")
    scale = struct.unpack_from(">I", data, mvhd + (20 if long else 12))[0]
    shown = round(length * scale)
    _put(data, mvhd + (24 if long else 16), long, shown)
    for trak in [b for b in _boxes(data, moov[2], moov[3]) if b[0] == b"trak"]:
        hdlr_box = _find(data, trak, b"mdia", b"hdlr")
        if hdlr_box is None or hdlr_box[2] + 12 > hdlr_box[3]:
            raise ValueError("damaged MP4 file")
        hdlr = hdlr_box[2]
        hidden = skip.get(bytes(data[hdlr + 8:hdlr + 12]))
        elst = _find(data, trak, b"edts", b"elst")
        if hidden is None or elst is None:
            raise ValueError("MP4 file without edit list")
        mdhd_box = _find(data, trak, b"mdia", b"mdhd")
        tkhd_box = _find(data, trak, b"tkhd")
        if mdhd_box is None or tkhd_box is None:
            raise ValueError("damaged MP4 file")
        mdhd, tkhd = mdhd_box[2], tkhd_box[2]
        mdhd_long, tkhd_long = data[mdhd] == 1, data[tkhd] == 1
        if mdhd + (24 if mdhd_long else 16) > mdhd_box[3] or tkhd + (36 if tkhd_long else 24) > tkhd_box[3]:
            raise ValueError("damaged MP4 file")
        media = struct.unpack_from(">I", data, mdhd + (20 if mdhd_long else 12))[0]
        _put(data, tkhd + (28 if tkhd_long else 20), tkhd_long, shown)
        _, box, body, end = elst
        if body + 8 > end:
            raise ValueError("MP4 file without edit list")
        wide = data[body] == 1
        fmt = ">QqI" if wide else ">IiI"
        delay = min(shown, round(-hidden * scale)) if hidden < 0 else 0
        if delay > 0 and body + 8 + 2 * struct.calcsize(fmt) <= end:
            # keep an empty edit before a late-starting track so A/V stays in sync
            count = 2
            entries = struct.pack(fmt, delay, -1, 0x10000) + struct.pack(fmt, shown - delay, 0, 0x10000)
        else:
            count = 1
            entries = struct.pack(fmt, shown, max(0, round(hidden * media)), 0x10000)
        new = body + 8 + len(entries)
        if new > end:
            raise ValueError("MP4 file without edit list")
        struct.pack_into(">I", data, body + 4, count)
        data[body + 8:new] = entries
        if end - new >= 8:
            if body - box == 16:
                struct.pack_into(">Q", data, box + 8, new - box)
            else:
                struct.pack_into(">I", data, box, new - box)
            struct.pack_into(">I4s", data, new, end - new, b"free")
