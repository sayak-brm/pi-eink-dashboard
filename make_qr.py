"""Rebuild pi/qr.png, the QR on the stale screen. Needs `pip install segno`."""
import os, segno

TEXT = "https://github.com/sayak-brm/pi-eink-dashboard/blob/main/CHANGE-SCREENS.md"   # a fork can point this at its own copy

here = os.path.dirname(os.path.abspath(__file__))
qr = segno.make(TEXT, error="l", micro=False)
size = qr.symbol_size(scale=3, border=2)[0]
if size > 120:
    raise SystemExit(f"text too long for the screen: {size} px")
qr.save(os.path.join(here, "pi", "qr.png"), scale=3, border=2)
print(f"version {qr.version}, {size} px")
