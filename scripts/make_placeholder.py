"""Generate placeholder.png for illustration library."""
from pathlib import Path
from PIL import Image, ImageDraw

out = Path(__file__).parent.parent / "illustrations"
out.mkdir(exist_ok=True)

img = Image.new("RGB", (512, 512), color=(240, 240, 240))
draw = ImageDraw.Draw(img)
# Draw a simple question mark icon in the center
draw.ellipse([156, 156, 356, 356], outline=(180, 180, 180), width=8)
draw.text((226, 196), "?", fill=(160, 160, 160))
img.save(out / "placeholder.png")
print(f"Created: {out / 'placeholder.png'}")
