"""The small code in a corner of the TV: a QR code that opens the photo page,
the page's address, or both. White on see-through black, so it stays subtle
on any photo but phones still read it. Chosen on the website's Settings page
(what to show, which corner, size slider, or off)."""
import time

from PIL import Image, ImageDraw, ImageFont

import common

try:
    import qrcode  # python3-qrcode from apt
except ImportError:  # older installs: show the address only
    qrcode = None

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BG = (0, 0, 0, 150)          # see-through black
FG = (255, 255, 255, 230)    # soft white
MARGIN = 48                  # from the screen edge (TVs can crop a little)

_cache = {}
_address = (0, None)


def address():
    """The page address, re-checked at most every 30 seconds."""
    global _address
    when, value = _address
    if time.time() - when > 30:
        _address = (time.time(), common.page_address())
    return _address[1]


def _font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default()


def _qr_matrix(url):
    q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, border=0)
    q.add_data(url)
    q.make(fit=True)
    return q.get_matrix()


def _box(w, h, px):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(im).rounded_rectangle((0, 0, w - 1, h - 1), radius=max(3, 2 * px), fill=BG)
    return im


def _tile(show, px, ip, corner):
    """The finished corner piece (RGBA), sized by px = TV pixels per QR square.
    The QR code and the address each get their own snug dark box; with both,
    the address box sits just under the QR box, lined up with the screen edge."""
    qr = show in ("qr_address", "qr") and qrcode is not None
    text = show in ("qr_address", "address_small", "address_big") or (show == "qr" and not qrcode)
    big = show == "address_big"
    parts = []
    if qr:
        m = _qr_matrix("http://%s/" % ip)
        pad = 2 * px                                # the QR's quiet margin
        qs = len(m) * px
        box = _box(qs + 2 * pad, qs + 2 * pad, px)
        d = ImageDraw.Draw(box)
        for y, row in enumerate(m):
            for x, on in enumerate(row):
                if on:
                    X, Y = pad + x * px, pad + y * px
                    d.rectangle((X, Y, X + px - 1, Y + px - 1), fill=FG)
        parts.append(box)
    if text:
        font = _font(FONT_BOLD if big else FONT, (22 if big else 9) * px)
        measure = ImageDraw.Draw(Image.new("L", (1, 1)))
        x0, y0, x1, y1 = measure.textbbox((0, 0), ip, font=font)
        tw, th = x1 - x0, y1 - y0
        padx, pady = (4 if big else 3) * px, (3 if big else 2) * px
        box = _box(tw + 2 * padx, th + 2 * pady, px)
        ImageDraw.Draw(box).text((padx - x0, pady - y0), ip, font=font, fill=FG)
        parts.append(box)
    gap = 2 * px
    w = max(p.width for p in parts)
    h = sum(p.height for p in parts) + gap * (len(parts) - 1)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 0
    for p in parts:
        # Line each box up with the screen edge it sits against.
        x = 0 if corner in ("bl", "tl") else w - p.width
        im.alpha_composite(p, (x, y))
        y += p.height + gap
    return im


def apply(im):
    """Returns the photo with the corner code on it (or unchanged if off)."""
    s = common.tv_code_settings()
    ip = address()
    if s["show"] == "off" or not ip:
        return im
    key = (s["show"], s["size"], ip, s["corner"])
    if key not in _cache:
        _cache.clear()
        _cache[key] = _tile(s["show"], s["size"], ip, s["corner"])
    tile = _cache[key]
    im = im.convert("RGB").copy()
    W, H = im.size
    x = MARGIN if s["corner"] in ("bl", "tl") else W - MARGIN - tile.width
    y = MARGIN if s["corner"] in ("tl", "tr") else H - MARGIN - tile.height
    im.paste(tile, (x, y), tile)
    return im
