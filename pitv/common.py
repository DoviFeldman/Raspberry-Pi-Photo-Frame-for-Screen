"""Shared paths, settings and image processing for Pi Photo TV."""
import json
import os
import threading

DATA = os.environ.get("PITV_DATA", "/var/lib/pitv")
ORIGINALS = os.path.join(DATA, "originals")
DISPLAY = os.path.join(DATA, "display")      # TV-ready 1920x1080 JPEGs
THUMBS = os.path.join(DATA, "thumbs")        # small previews for the gallery
INCOMING = os.path.join(DATA, "incoming")    # partial uploads
CONFIG_PATH = os.path.join(DATA, "config.json")
STATE_PATH = os.path.join(DATA, "slideshow_state.json")
KEYS_PATH = os.path.join(DATA, "keys.json")

SCREEN_W, SCREEN_H = 1920, 1080
AP_IP = "192.168.4.1"

DEFAULTS = {
    "password": "laura",
    "slide_seconds": 8,
    "ap_ssid": "raspberry pi tv",
    "country": "US",
}

# Two ways to run it (set by install.sh, stored in config.json):
#   "home"      the Pi joins the house wifi; phones on that wifi open
#               http://pitv.local. No wifi of its own. (default for new installs)
#   "own_wifi"  the Pi also makes its own open wifi "raspberry pi tv" with a
#               popup page, for places that have no wifi.
# Pis installed before modes existed have no setting and were own_wifi.
HOME, OWN_WIFI = "home", "own_wifi"


def network_mode(cfg=None):
    mode = (cfg or load_config()).get("network_mode")
    return HOME if mode == HOME else OWN_WIFI


# The small code in a corner of the TV (set on the website's Settings page):
#   tv_code         what to show: "qr_address" (QR code + address under it),
#                   "qr", "address_small", "address_big" or "off"
#   tv_code_corner  "br", "bl", "tr" or "tl"
#   tv_code_size    TV pixels per QR square, 2-8 (the size slider). Missing =
#                   about 1 inch, worked out from the TV's reported size.
TV_CODE_SHOW = ("qr_address", "qr", "address_small", "address_big", "off")
TV_CODE_CORNERS = ("br", "bl", "tr", "tl")
TV_CODE_MIN, TV_CODE_MAX = 2, 8   # under 2 px per square phones can't read it
QR_SQUARES = 25                   # smallest QR (21 squares) + a 2-square margin each side


def tv_width_inches():
    """Screen width the TV reports about itself (EDID), or None. Our own
    stand-in description for TVs that report nothing (maker "PTV") is not a
    real size, so it doesn't count."""
    import glob
    for path in glob.glob("/sys/class/drm/card*-HDMI-A-*/edid"):
        try:
            with open(path, "rb") as f:
                edid = f.read(128)
        except OSError:
            continue
        if len(edid) < 23 or edid[8:10] == b"\x42\x96" or not edid[21]:
            continue
        return edid[21] / 2.54
    return None


def tv_code_auto_size():
    """Pixels per QR square for a code about 1 inch wide. If the TV doesn't
    say how big it is, guess a 50 inch TV (the photos are 1920 wide)."""
    width = tv_width_inches() or 50 * 0.8716  # 16:9 screen, 50" corner to corner
    per_inch = SCREEN_W / width
    return max(TV_CODE_MIN, min(TV_CODE_MAX, round(per_inch / QR_SQUARES)))


def tv_code_settings(cfg=None):
    cfg = cfg or load_config()
    show = cfg.get("tv_code")
    corner = cfg.get("tv_code_corner")
    try:
        size = int(cfg["tv_code_size"])
    except (KeyError, TypeError, ValueError):
        size = tv_code_auto_size()
    return {
        "show": show if show in TV_CODE_SHOW else "qr_address",
        "corner": corner if corner in TV_CODE_CORNERS else "br",
        "size": max(TV_CODE_MIN, min(TV_CODE_MAX, size)),
    }


def page_address():
    """The address phones use to open the photo page from the TV's corner
    code: the Pi's own wifi address in the own wifi version, otherwise its
    address on the house wifi (None while it isn't on one)."""
    return AP_IP if network_mode() == OWN_WIFI else wlan_ip()


def wlan_ip():
    """The Pi's address on the wifi it joined (house wifi or hotspot)."""
    import subprocess
    try:
        out = subprocess.run(["ip", "-4", "-o", "addr", "show", "wlan0"], capture_output=True,
                             text=True, timeout=5).stdout
        return out.split("inet ")[1].split("/")[0] if "inet " in out else None
    except (OSError, subprocess.TimeoutExpired, IndexError):
        return None

_lock = threading.Lock()


def ensure_dirs():
    for d in (DATA, ORIGINALS, DISPLAY, THUMBS, INCOMING):
        os.makedirs(d, exist_ok=True)


def read_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, value):
    """Atomic write so a power cut never leaves a half-written file."""
    tmp = path + ".tmp"
    with _lock:
        with open(tmp, "w") as f:
            json.dump(value, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)


def load_config():
    cfg = dict(DEFAULTS)
    cfg.update(read_json(CONFIG_PATH, {}))
    return cfg


def save_config(changes):
    cfg = read_json(CONFIG_PATH, {})
    cfg.update(changes)
    write_json(CONFIG_PATH, cfg)


def display_photos():
    """Photo ids in upload order (ids start with a millisecond timestamp)."""
    try:
        names = os.listdir(DISPLAY)
    except OSError:
        return []
    return sorted(n[:-4] for n in names if n.endswith(".jpg") and not n.startswith("."))


def heif_to_jpeg(src):
    """iPhone HEIC and AVIF photos: Pillow on the Pi can't read them, but
    libheif's heif-dec can (about 8 s for a 12MP photo on a Pi Zero)."""
    import subprocess
    out = os.path.join(INCOMING, os.path.basename(src) + ".heif.jpg")
    subprocess.run(["heif-dec", "--quality", "92", src, out], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=240)
    return out


def process_photo(photo_id, src):
    """Make the TV version (photo on a soft blurred backdrop) and a thumbnail."""
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    try:
        import pillow_heif  # optional: lets raw iPhone HEIC files work too
        pillow_heif.register_heif_opener()
    except ImportError:
        pass

    try:
        im = Image.open(src)
    except Exception:
        im = Image.open(heif_to_jpeg(src))
    # draft() makes the JPEG decoder skip detail we don't need: a 12MP photo
    # decodes several times faster, which matters a lot on a Pi Zero.
    im.draft("RGB", (SCREEN_W, SCREEN_W))
    im = ImageOps.exif_transpose(im).convert("RGB")

    fit = im.copy()
    fit.thumbnail((SCREEN_W, SCREEN_H), Image.LANCZOS if max(im.size) < 4000 else Image.BILINEAR)

    bg = ImageOps.fit(im, (96, 54), Image.BILINEAR)
    bg = bg.filter(ImageFilter.GaussianBlur(3))
    bg = ImageEnhance.Brightness(bg).enhance(0.45)
    bg = bg.resize((SCREEN_W, SCREEN_H), Image.BILINEAR)
    bg.paste(fit, ((SCREEN_W - fit.width) // 2, (SCREEN_H - fit.height) // 2))

    tmp = os.path.join(DISPLAY, "." + photo_id + ".jpg")
    bg.save(tmp, "JPEG", quality=92)
    thumb = fit.copy()
    thumb.thumbnail((360, 360))
    thumb.save(os.path.join(THUMBS, photo_id + ".jpg"), "JPEG", quality=78)
    # Rename last: the slideshow only ever sees finished files.
    os.replace(tmp, os.path.join(DISPLAY, photo_id + ".jpg"))
    converted = os.path.join(INCOMING, os.path.basename(src) + ".heif.jpg")
    if os.path.exists(converted):
        os.remove(converted)


def serve():
    """Helper mode for the web server: one photo per line ("id<TAB>path") in,
    "ok" or "error ..." out, until stdin closes."""
    import sys
    for line in sys.stdin:
        photo_id, path = line.rstrip("\n").split("\t", 1)
        try:
            process_photo(photo_id, path)
            print("ok", flush=True)
        except Exception as e:
            print("error %s" % str(e).replace("\n", " ")[:200], flush=True)


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--serve"]:
        serve()
    else:
        process_photo(sys.argv[1], sys.argv[2])
