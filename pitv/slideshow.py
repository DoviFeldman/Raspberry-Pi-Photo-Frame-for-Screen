#!/usr/bin/env python3
"""Shows the photos full-screen on the HDMI TV by drawing straight to the
framebuffer (no desktop needed). Remembers where it was, and after a restart
picks up 5 photos before that spot. New uploads are shown right away."""
import os
import sys
import time

from PIL import Image, ImageChops, ImageDraw, ImageFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common  # noqa: E402
import overlay  # noqa: E402

FB = os.environ.get("PITV_FB", "/dev/fb0")
FB_SYS = "/sys/class/graphics/" + os.path.basename(FB)
RESUME_BACK = 5
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def read_sys(name, default):
    try:
        with open(os.path.join(FB_SYS, name)) as f:
            return f.read().strip()
    except OSError:
        return default


def fb_geometry():
    w, h = (int(v) for v in read_sys("virtual_size", "1920,1080").split(","))
    bpp = int(read_sys("bits_per_pixel", "32"))
    stride = int(read_sys("stride", str(w * bpp // 8)))
    return w, h, bpp, stride


def to_fb_bytes(im, bpp):
    if bpp == 32:
        return im.tobytes("raw", "BGRX")
    if bpp == 24:
        return im.tobytes("raw", "BGR")
    # 16 bit RGB565, little endian: build the two bytes with Pillow channel maths.
    r, g, b = im.split()
    lo = ImageChops.add(g.point(lambda v: (v >> 2 & 7) << 5), b.point(lambda v: v >> 3))
    hi = ImageChops.add(r.point(lambda v: v >> 3 << 3), g.point(lambda v: v >> 5))
    return Image.merge("LA", (lo, hi)).tobytes()


def draw(im):
    w, h, bpp, stride = fb_geometry()
    if im.size != (w, h):
        im = im.resize((w, h), Image.BILINEAR)
    data = to_fb_bytes(im.convert("RGB"), bpp)
    row = w * bpp // 8
    try:
        with open(FB, "r+b" if os.path.exists(FB) else "wb") as f:
            if stride == row:
                f.write(data)
            else:
                for y in range(h):
                    f.seek(y * stride)
                    f.write(data[y * row:(y + 1) * row])
    except OSError as e:
        print("cannot draw to", FB, e, flush=True)


def font(path, size):
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        try:
            return ImageFont.load_default(size)
        except TypeError:  # Pillow older than 10.1
            return ImageFont.load_default()


def welcome_screen():
    cfg = common.load_config()
    im = Image.new("RGB", (common.SCREEN_W, common.SCREEN_H), (29, 26, 47))
    d = ImageDraw.Draw(im)
    d.text((960, 250), "Family Photo TV", font=font(FONT_BOLD, 110), fill=(255, 179, 71), anchor="mm")
    d.text((960, 380), "No photos yet. Here's how to add some:", font=font(FONT, 48),
           fill=(185, 178, 214), anchor="mm")
    ip = common.wlan_ip()
    if common.network_mode(cfg) == common.HOME:
        lines = ["1.  Put your phone on the house wifi",
                 "2.  Open  pitv.local" + ("   or   %s" % ip if ip else ""),
                 "3.  Tap  Choose photos"]
        if not ip:
            lines.append("(The TV isn't on a wifi yet. It keeps trying.)")
    else:
        lines = ["1.  On your phone, join the wifi  “%s”" % cfg["ap_ssid"],
                 "2.  A page pops up (or open  %s )" % common.AP_IP,
                 "3.  Tap  Choose photos"]
        if ip:
            lines.append("On the hotspot instead? Open  %s  or  pitv.local" % ip)
    for i, line in enumerate(lines):
        d.text((300, 520 + i * 110), line, font=font(FONT, 56), fill=(251, 247, 255))
    return im


def with_address(im):
    """Small corner note with the website address, shown for the first
    minutes after power-on so people can find the page on the house wifi."""
    ip = common.wlan_ip()
    if not ip:
        return im
    im = im.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    text = "Add photos:  pitv.local   or   %s" % ip
    f = font(FONT, 34)
    x0, y0, x1, y1 = d.textbbox((0, 0), text, font=f)
    w, h = x1 - x0 + 48, y1 - y0 + 30
    X, Y = common.SCREEN_W - w - 40, common.SCREEN_H - h - 40
    d.rounded_rectangle((X, Y, X + w, Y + h), radius=18, fill=(29, 26, 47))
    d.text((X + 24 - x0, Y + 15 - y0), text, font=f, fill=(251, 247, 255))
    return im


class State:
    def __init__(self):
        self.current = common.read_json(common.STATE_PATH, {}).get("current")

    def save(self, photo_id):
        self.current = photo_id
        try:
            common.write_json(common.STATE_PATH, {"current": photo_id, "time": time.time()})
        except OSError:
            pass


def config_mtime():
    try:
        return os.stat(common.CONFIG_PATH).st_mtime
    except OSError:
        return 0


def start_index(photos, current):
    """Where to begin after a restart: 5 before the last photo shown."""
    if not current:
        return 0
    # Photo ids sort by upload time, so even a deleted photo has a place.
    pos = sum(1 for p in photos if p < current)
    return max(0, pos - RESUME_BACK)


def main():
    common.ensure_dirs()
    # Hide the blinking text cursor on the TV.
    try:
        with open("/sys/class/graphics/fbcon/cursor_blink", "w") as f:
            f.write("0")
    except OSError:
        pass

    state = State()
    photos = common.display_photos()
    known = set(photos)
    index = start_index(photos, state.current) if photos else 0
    fresh = []  # just-uploaded photos jump the line
    welcome_drawn = 0
    show_address_until = time.time() + 180

    while True:
        photos = common.display_photos()
        if not photos:
            # Redraw every minute in case the TV was plugged in later.
            if time.time() - welcome_drawn > 60:
                draw(welcome_screen())
                welcome_drawn = time.time()
            time.sleep(3)
            continue
        welcome_drawn = 0

        new = [p for p in photos if p not in known]
        known = set(photos)
        if new and len(new) < len(photos):
            fresh.extend(new)

        detour = bool(fresh)
        if detour:
            photo_id = fresh.pop(0)
            if photo_id not in known:
                continue
        else:
            index %= len(photos)
            photo_id = photos[index]
            index += 1

        started = time.time()
        try:
            with Image.open(os.path.join(common.DISPLAY, photo_id + ".jpg")) as im:
                photo = im.convert("RGB")
        except OSError:
            continue  # deleted while we were looking at it

        def compose():
            out = photo
            # With the corner code off, the address still shows for the first
            # 3 minutes after power-on (unplug + replug to see it again).
            if (show_address_until > time.time() and common.network_mode() == common.HOME
                    and common.tv_code_settings()["show"] == "off"):
                out = with_address(out)
            return overlay.apply(out)

        draw(compose())
        if not detour:
            # Remember our place in the main loop (not the new-photo detour).
            state.save(photo_id)
        # Wait for the next photo. If the settings change meanwhile (someone
        # moving the corner code on the website), redraw this photo straight away.
        seen = config_mtime()
        while True:
            delay = common.load_config()["slide_seconds"]
            left = max(1, delay) - (time.time() - started)
            if left <= 0:
                break
            time.sleep(min(0.5, left))
            now = config_mtime()
            if now != seen:
                seen = now
                draw(compose())


if __name__ == "__main__":
    main()
