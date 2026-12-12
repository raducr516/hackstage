"""The fonts of the text layer (card A10, step 3): read from the project folder
(`assets/fonts/`, OFL, see `assets/fonts/OFL*.txt`), given to libass explicitly
(`fontsdir`), and measured here so the layer can wrap lines itself and know the
box of every text before it is burnt.

A minimal TrueType reader: the family name (`name`, id 1), the units per em
(`head`), the advance widths (`hhea` + `hmtx`) and the character map (`cmap`,
format 4 or 12). Nothing else is needed for widths and for "does the font have
ș, ț, ă, î, â".
"""
from __future__ import annotations

import struct
from functools import lru_cache
from pathlib import Path

FONTS_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"


class Font:
    def __init__(self, path: Path):
        self.path = Path(path)
        data = self.path.read_bytes()
        n = struct.unpack(">H", data[4:6])[0]
        tables = {}
        for i in range(n):
            tag, _, off, ln = struct.unpack(">4sIII", data[12 + 16 * i: 28 + 16 * i])
            tables[tag.decode("latin-1")] = (off, ln)
        self.units = struct.unpack(">H", data[tables["head"][0] + 18: tables["head"][0] + 20])[0]
        hh = tables["hhea"][0]
        self.ascent, self.descent = struct.unpack(">hh", data[hh + 4: hh + 8])
        n_hm = struct.unpack(">H", data[hh + 34: hh + 36])[0]
        hm = tables["hmtx"][0]
        self.adv = [struct.unpack(">H", data[hm + 4 * i: hm + 4 * i + 2])[0] for i in range(n_hm)]
        self.cmap = self._cmap(data, tables["cmap"][0])
        self.family = self._name(data, tables["name"][0], 1)

    @staticmethod
    def _cmap(data: bytes, base: int) -> dict[int, int]:
        n = struct.unpack(">H", data[base + 2: base + 4])[0]
        best = None
        for i in range(n):
            pid, eid, off = struct.unpack(">HHI", data[base + 4 + 8 * i: base + 12 + 8 * i])
            fmt = struct.unpack(">H", data[base + off: base + off + 2])[0]
            if (pid, eid, fmt) in ((3, 10, 12), (0, 4, 12)):
                best = (fmt, base + off)
                break
            if fmt == 4 and (pid, eid) in ((3, 1), (0, 3)) and best is None:
                best = (fmt, base + off)
        out: dict[int, int] = {}
        if best is None:
            return out
        fmt, o = best
        if fmt == 12:
            groups = struct.unpack(">I", data[o + 12: o + 16])[0]
            for g in range(groups):
                a, b, gid = struct.unpack(">III", data[o + 16 + 12 * g: o + 28 + 12 * g])
                for cp in range(a, b + 1):
                    out[cp] = gid + cp - a
            return out
        segx2 = struct.unpack(">H", data[o + 6: o + 8])[0]
        seg = segx2 // 2
        ends = struct.unpack(f">{seg}H", data[o + 14: o + 14 + segx2])
        starts = struct.unpack(f">{seg}H", data[o + 16 + segx2: o + 16 + 2 * segx2])
        deltas = struct.unpack(f">{seg}h", data[o + 16 + 2 * segx2: o + 16 + 3 * segx2])
        ro_base = o + 16 + 3 * segx2
        ros = struct.unpack(f">{seg}H", data[ro_base: ro_base + segx2])
        for k in range(seg):
            for cp in range(starts[k], ends[k] + 1):
                if cp == 0xFFFF:
                    continue
                if ros[k] == 0:
                    gid = (cp + deltas[k]) & 0xFFFF
                else:
                    at = ro_base + 2 * k + ros[k] + 2 * (cp - starts[k])
                    gid = struct.unpack(">H", data[at: at + 2])[0]
                    if gid:
                        gid = (gid + deltas[k]) & 0xFFFF
                if gid:
                    out[cp] = gid
        return out

    @staticmethod
    def _name(data: bytes, base: int, want: int) -> str:
        count, str_off = struct.unpack(">HH", data[base + 2: base + 6])
        found = ""
        for i in range(count):
            pid, eid, lid, nid, ln, off = struct.unpack(">HHHHHH", data[base + 6 + 12 * i: base + 18 + 12 * i])
            if nid != want:
                continue
            raw = data[base + str_off + off: base + str_off + off + ln]
            if pid == 3 or pid == 0:
                return raw.decode("utf-16-be", errors="replace")
            found = found or raw.decode("latin-1", errors="replace")
        return found

    def has(self, ch: str) -> bool:
        return all(ord(x) in self.cmap for x in ch if not x.isspace())

    def width(self, text: str, px: float) -> float:
        """The advance width of `text` at `px` pixels per em (kerning ignored)."""
        miss = self.adv[self.cmap.get(ord("?"), 0)] if self.adv else 0
        total = 0
        for ch in text:
            gid = self.cmap.get(ord(ch))
            total += self.adv[min(gid, len(self.adv) - 1)] if gid is not None else miss
        return total * px / self.units


@lru_cache(maxsize=None)
def font(name: str) -> Font:
    return Font(FONTS_DIR / name)


def wrap(text: str, f: Font, px: float, max_w: float, spacing: float = 0.0) -> list[str]:
    """Greedy word wrap at `max_w` pixels; a word longer than the line is cut."""
    words = text.split()
    lines: list[str] = []
    cur = ""

    def w(s: str) -> float:
        return f.width(s, px) + spacing * max(len(s) - 1, 0)
    for word in words:
        while w(word) > max_w:  # a single word wider than the line: split it
            k = len(word)
            while k > 1 and w(word[:k]) > max_w:
                k -= 1
            if cur:
                lines.append(cur)
                cur = ""
            lines.append(word[:k])
            word = word[k:]
        trial = f"{cur} {word}" if cur else word
        if w(trial) <= max_w:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines
