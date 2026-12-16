"""Render the output of the offline inspection as a short GIF (requires Pillow)."""
from pathlib import Path
from subprocess import check_output
from sys import executable
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
output = check_output([executable, str(ROOT / "examples/inspect_release.py")], text=True)
sections = output.strip().split("\n\n")[:4]
font_dir = Path("/usr/share/fonts/truetype/dejavu")
# On systems without these fonts, Pillow can load its bundled default font.
def font(name, size):
    try:
        return ImageFont.truetype(str(font_dir / name), size)
    except OSError:
        return ImageFont.load_default(size=size)

heading = font("DejaVuSans-Bold.ttf", 40)
body = font("DejaVuSansMono.ttf", 24)
small = font("DejaVuSans.ttf", 19)
frames = []
for i, section in enumerate(sections):
    title, *lines = section.splitlines()
    im = Image.new("RGB", (1200, 510), "#f3f7f9")
    draw = ImageDraw.Draw(im)
    draw.rounded_rectangle((24,24,1176,486), radius=16, fill="white", outline="#d0dce4", width=2)
    draw.text((55,48), "FDA DRUG SHORTAGES  /  OFFLINE WALKTHROUGH", fill="#087f75", font=small)
    draw.text((55,87), title, fill="#183955", font=heading)
    draw.line((55,146,1145,146),fill="#d0dce4",width=2)
    y = 170
    for line in lines:
        line = line.strip()
        if line.startswith("ZIP SHA-256:"):
            draw.text((55,y),"ZIP SHA-256:",fill="#183955",font=body)
            y += 35
            line = line.split(": ",1)[1]
        draw.text((55,y),line,fill="#183955",font=body)
        y += 35
    draw.line((55,445,1145,445),fill="#d0dce4",width=2)
    draw.text((55,455),"Source ZIP + saved AWS reports · not a live AWS session",fill="#475569",font=small)
    frames.append(im)
frames[0].save(ROOT / "diagrams/release-walkthrough.gif", save_all=True,
               append_images=frames[1:], duration=[4000,6000,6000,5000], loop=0, optimize=True)
