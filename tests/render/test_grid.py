import pytest
from PIL import Image

from kairo.render.grid import render_grid


def _solid(color: tuple[int, int, int]) -> Image.Image:
    return Image.new("RGB", (640, 480), color)


def test_render_grid_size_and_mode():
    frames = [_solid((i * 30, 80, 120)) for i in range(6)]
    subs = [f"fala {i} de teste" for i in range(6)]
    out = render_grid(frames, subs)
    assert out.size == (1080, 1620)
    assert out.mode == "RGB"


def test_render_grid_rejects_wrong_count():
    with pytest.raises(ValueError):
        render_grid([_solid((0, 0, 0))] * 5, ["x"] * 5)
