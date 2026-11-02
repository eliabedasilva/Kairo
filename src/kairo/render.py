"""Render da imagem-recorte 2x3 com legenda estilo meme."""

from PIL import Image, ImageDraw, ImageFont

GRID_COLS = 2
GRID_ROWS = 3
GRID_CELLS = GRID_COLS * GRID_ROWS


def _load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:\\Windows\\Fonts\\arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "arialbd.ttf",
    ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _wrap(draw: ImageDraw.ImageDraw, text: str, font, max_width: int) -> list[str]:
    words = text.split()
    lines: list[str] = []
    current = ""
    for word in words:
        trial = f"{current} {word}".strip()
        if draw.textlength(trial, font=font) <= max_width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _cover_resize(frame: Image.Image, cell_w: int, cell_h: int) -> Image.Image:
    img = frame.convert("RGB")
    scale = max(cell_w / img.width, cell_h / img.height)
    new_w = max(1, int(img.width * scale))
    new_h = max(1, int(img.height * scale))
    img = img.resize((new_w, new_h), Image.BICUBIC)
    left = (new_w - cell_w) // 2
    top = (new_h - cell_h) // 2
    return img.crop((left, top, left + cell_w, top + cell_h))


def render_grid(
    frames: list[Image.Image],
    subtitles: list[str],
    width: int = 1080,
    height: int = 1620,
    subtitle_color: str = "yellow",
) -> Image.Image:
    if len(frames) != GRID_CELLS or len(subtitles) != GRID_CELLS:
        raise ValueError(f"esperado 6 frames e 6 legendas, veio {len(frames)} e {len(subtitles)}")

    color_map = {
        "yellow": (255, 235, 59),
        "white": (255, 255, 255),
    }
    fill = color_map.get(subtitle_color.lower(), (255, 235, 59))

    cell_w = width // GRID_COLS
    cell_h = height // GRID_ROWS
    canvas = Image.new("RGB", (width, height), (0, 0, 0))

    for idx in range(GRID_CELLS):
        row, col = divmod(idx, GRID_COLS)
        x0, y0 = col * cell_w, row * cell_h
        canvas.paste(_cover_resize(frames[idx], cell_w, cell_h), (x0, y0))

        draw = ImageDraw.Draw(canvas)
        font_size = 40
        font = _load_font(font_size)
        lines = _wrap(draw, subtitles[idx], font, cell_w - 48)
        while len(lines) > 2 and font_size > 24:
            font_size -= 2
            font = _load_font(font_size)
            lines = _wrap(draw, subtitles[idx], font, cell_w - 48)
        lines = lines[:2]

        stroke = max(2, font_size // 10)
        line_h = font_size + 10
        total_h = line_h * len(lines)
        ty = y0 + cell_h - total_h - 20
        for line in lines:
            tw = draw.textlength(line, font=font)
            tx = x0 + (cell_w - tw) / 2
            draw.text((tx, ty), line, font=font, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
            ty += line_h

    return canvas
