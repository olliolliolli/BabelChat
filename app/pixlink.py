"""Pixel link, the program's side (the addon's side is BabelWoW/PixelLink.lua).
The addon draws every chat message as a strip of coloured squares at the top left corner of
the game; this reads that strip from the screen 30 times a second, checks each packet and
turns the byte stream back into records:
  ('C', type, channel number, channel, author, author's language, text)   a chat line
  ('U', name, language)   a player with BabelChat      ('M', my name, my language)"""
import ctypes, threading, time
from ctypes import wintypes

N, PX, PH, HEAD = 256, 3, 1, 8   # squares, their width and height in screen pixels
CAP = (N - HEAD) // 4 * 3
MARK = [51, 12, 51, 12]
user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32

def symbols_from_pixels(row):
    """row: list of (r, g, b) at the centre of each square -> symbols"""
    out = []
    for r, g, b in row:
        lv = lambda v: max(0, min(3, int(round(v / 85.0))))
        out.append(lv(r) * 16 + lv(g) * 4 + lv(b))
    return out

def decode_packet(sym):
    """symbols of one packet -> (seq, bytes) or None when it is not a whole, valid packet"""
    if len(sym) < N or sym[:4] != MARK: return None
    seq, n, chk = sym[4], sym[5] * 64 + sym[6], sym[7]
    if n > CAP: return None
    data = bytearray()
    for i in range(HEAD, HEAD + (n + 2) // 3 * 4, 4):
        v = (sym[i] << 18) | (sym[i + 1] << 12) | (sym[i + 2] << 6) | sym[i + 3]
        data += bytes(((v >> 16) & 255, (v >> 8) & 255, v & 255))
    total = sum(data)   # the padding bytes are 0, as in the addon
    data = bytes(data[:n])
    if total % 64 != chk: return None
    return seq, data

class Stream:
    """packets in order -> records; a lost packet drops only the record it cut"""
    def __init__(self, on_record):
        self.on_record, self.seq, self.buf, self.skip = on_record, None, b'', False
    def feed(self, seq, data):
        if seq == self.seq: return False          # the same packet, seen again
        if self.seq is not None and seq != (self.seq + 1) % 64:
            self.buf, self.skip = b'', True          # a gap: the next record starts after the next newline
        self.seq = seq
        self.buf += data
        while b'\n' in self.buf:
            line, self.buf = self.buf.split(b'\n', 1)
            if self.skip: self.skip = False; continue
            f = line.decode('utf-8', 'replace').split('\t')
            if f and f[0] in ('C', 'U', 'M'): self.on_record(tuple(f))
        return True

class Link:
    def __init__(self, on_record, hz=30):
        self.stream = Stream(on_record)
        self.hz, self.alive = hz, 0.0          # alive: time of the last valid packet
        threading.Thread(target=self.run, daemon=True).start()

    @staticmethod
    def origin():
        h = user32.FindWindowW('waApplication Window', None) or user32.FindWindowW(None, 'World of Warcraft')
        if not h or user32.IsIconic(h): return None
        pt = wintypes.POINT(0, 0); user32.ClientToScreen(h, ctypes.byref(pt))
        return pt.x, pt.y

    def grab(self, x, y):
        """the strip's middle row from the screen -> [(r, g, b)] per square"""
        w, h = N * PX, PH
        sdc = user32.GetDC(0); mdc = gdi32.CreateCompatibleDC(sdc)
        bmp = gdi32.CreateCompatibleBitmap(sdc, w, h); old = gdi32.SelectObject(mdc, bmp)
        gdi32.BitBlt(mdc, 0, 0, w, h, sdc, x, y, 0x00CC0020)
        class BMI(ctypes.Structure):
            _fields_ = [('biSize', wintypes.DWORD), ('biWidth', wintypes.LONG), ('biHeight', wintypes.LONG), ('biPlanes', wintypes.WORD),
                        ('biBitCount', wintypes.WORD), ('biCompression', wintypes.DWORD), ('biSizeImage', wintypes.DWORD),
                        ('biXPelsPerMeter', wintypes.LONG), ('biYPelsPerMeter', wintypes.LONG), ('biClrUsed', wintypes.DWORD), ('biClrImportant', wintypes.DWORD)]
        bi = BMI(ctypes.sizeof(BMI), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
        buf = (ctypes.c_ubyte * (w * h * 4))()
        gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
        gdi32.SelectObject(mdc, old); gdi32.DeleteObject(bmp); gdi32.DeleteDC(mdc); user32.ReleaseDC(0, sdc)
        row = (PH // 2) * w * 4
        return [(buf[row + (i * PX + PX // 2) * 4 + 2], buf[row + (i * PX + PX // 2) * 4 + 1], buf[row + (i * PX + PX // 2) * 4]) for i in range(N)]

    def run(self):
        while True:
            try:
                o = self.origin()
                if not o: time.sleep(1); continue
                p = decode_packet(symbols_from_pixels(self.grab(*o)))
                if p:
                    self.alive = time.time()
                    self.stream.feed(*p)
            except Exception:
                time.sleep(0.5)
            time.sleep(1.0 / self.hz)
