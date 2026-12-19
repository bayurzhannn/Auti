"""A4 printable schedule exported from the adult preview."""
from io import BytesIO
from math import ceil

from PIL import Image, ImageDraw, ImageFont, ImageOps

from common import BASE_DIR

FONT = BASE_DIR / "static" / "Nunito.ttf"
INK = "#183d3a"
BRAND = "#086d60"


def centered(draw, box, text, size, color=INK):
    x, y, width = box
    while size >= 14:
        font = ImageFont.truetype(str(FONT), size)
        font.set_variation_by_axes([850])
        if draw.textlength(text, font=font) <= width:
            break
        size -= 2
    draw.text((x, y), text, font=font, fill=color, anchor="mm")


def schedule_pdf(title, captions, pictures):
    pages = []
    for start in range(0, len(captions), 8):
        page = Image.new("RGB", (1240, 1754), "white")
        draw = ImageDraw.Draw(page)
        centered(draw, (620, 74, 1110), title, 54)
        height = 1472 // ceil(min(len(captions) - start, 8) / 2)
        for i, text in enumerate(captions[start:start+8]):
            x, y = 68 + i % 2 * 564, 145 + i // 2 * height
            draw.rounded_rectangle((x, y, x+540, y+height-22), 24, outline="#9ac7b9", width=3)
            draw.ellipse((x+20, y+20, x+82, y+82), BRAND)
            centered(draw, (x+51, y+51, 54), str(start+i+1), 36, "white")
            draw.rounded_rectangle((x+470, y+25, x+515, y+70), 8, outline=INK, width=3)
            with Image.open(pictures[start+i]) as src:
                tile = ImageOps.contain(src.convert("RGB"), (366, height-112))
                page.paste(tile, (x+270-tile.width//2, y+12+(height-112-tile.height)//2))
            centered(draw, (x+270, y+height-66, 505), text, 34)
        centered(draw, (620, 1668, 920), "NeuroStep", 32, BRAND)
        pages.append(page)
    out = BytesIO()
    pages[0].save(out, "PDF", resolution=150, quality=93, save_all=True, append_images=pages[1:])
    return out.getvalue()
