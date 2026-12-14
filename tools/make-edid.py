# Standard 1920x1080@60 (CEA VIC 16, 148.5 MHz) screen description (EDID)
# for TVs whose own description the Pi can't read.
b = bytearray(128)
b[0:8] = bytes([0, 255, 255, 255, 255, 255, 255, 0])
b[8:10] = bytes([0x42, 0x96])            # maker "PTV"
b[10:12] = bytes([1, 0]); b[16] = 1; b[17] = 36
b[18], b[19] = 1, 3
b[20] = 0x80; b[21], b[22] = 80, 45; b[23] = 120; b[24] = 0x0A
b[25:35] = bytes([0xEE, 0x91, 0xA3, 0x54, 0x4C, 0x99, 0x26, 0x0F, 0x50, 0x54])
b[35:38] = bytes([0x21, 0x08, 0x00])
b[38:54] = bytes([0xD1, 0xC0] + [1, 1] * 7)
b[54:72] = bytes([0x02, 0x3A, 0x80, 0x18, 0x71, 0x38, 0x2D, 0x40, 0x58, 0x2C,
                  0x45, 0x00, 0x20, 0xC2, 0x31, 0x00, 0x00, 0x1E])
b[72:90] = bytes([0, 0, 0, 0xFC, 0]) + b"PiPhotoTV\n   "
b[90:108] = bytes([0, 0, 0, 0xFD, 0, 0x17, 0x3D, 0x0F, 0x44, 0x0F, 0x00, 0x0A] + [0x20] * 6)
b[108:126] = bytes([0, 0, 0, 0x10, 0] + [0] * 13)
b[126] = 1
b[127] = (-sum(b[:127])) % 256

e = bytearray(128)
blocks = bytes([0x42, 0x90, 0x04,                      # video: VIC 16 (native), VIC 4
                0x65, 0x03, 0x0C, 0x00, 0x10, 0x00])   # HDMI vendor block, phys 1.0.0.0
e[0], e[1] = 2, 3
e[2] = 4 + len(blocks)
e[4:4 + len(blocks)] = blocks
e[127] = (-sum(e[:127])) % 256

out = bytes(b + e)
assert len(out) == 256 and sum(b) % 256 == 0 and sum(e) % 256 == 0
import sys
open(sys.argv[1] if len(sys.argv) > 1 else "/lib/firmware/edid/pitv-1080p.bin", "wb").write(out)
print("wrote 256-byte EDID, checksums ok")
