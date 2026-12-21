"""Draw a cartoon fundus photo so the demo runs even with no real images downloaded.

These are obviously synthetic (they are drawings, not photos) and only stand in for real photos.
Run `python simulation/fetch_demo_images.py` to use real, openly licensed DeepDRiD photos instead.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

SIZE = 512


def _vessel(draw: ImageDraw.ImageDraw, rng: np.random.Generator, start, angle: float, width: float, length: int):
    x, y = start
    for _ in range(length):
        angle += rng.normal(0, 0.12)
        nx, ny = x + 6 * math.cos(angle), y + 6 * math.sin(angle)
        draw.line([(x, y), (nx, ny)], fill=(120, 20, 15), width=max(int(width), 1))
        x, y = nx, ny
        width *= 0.985
        if rng.random() < 0.03 and width > 2:
            _vessel(draw, rng, (x, y), angle + rng.choice([-0.7, 0.7]), width * 0.7, length // 2)
        if (x - SIZE / 2) ** 2 + (y - SIZE / 2) ** 2 > 230 ** 2:
            break


def synth_fundus(grade: int, eye: str = "R", seed: int = 0, ungradable: bool = False) -> Image.Image:
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:SIZE, 0:SIZE]
    r = np.hypot(xx - SIZE / 2, yy - SIZE / 2) / 240
    base = np.zeros((SIZE, SIZE, 3), np.float32)
    shade = np.clip(1.05 - 0.45 * r ** 2, 0, 1)[..., None]
    base[:] = np.array([205, 92, 40], np.float32) * shade
    disc_x = SIZE / 2 + (95 if eye == "R" else -95)
    disc_y = SIZE / 2 + rng.normal(0, 8)
    mac = np.hypot(xx - SIZE / 2, yy - SIZE / 2)
    base *= (1 - 0.25 * np.exp(-(mac / 45) ** 2))[..., None]
    base[r > 1] = 0
    img = Image.fromarray(np.clip(base, 0, 255).astype(np.uint8))
    d = ImageDraw.Draw(img)

    for k in range(4):  # main arcades leaving the optic disc
        ang = (-0.6 if k < 2 else 0.6) + (math.pi if eye == "R" else 0) + rng.normal(0, 0.15)
        ang += (-0.35 if k % 2 else 0.35)
        _vessel(d, rng, (disc_x, disc_y), ang, 7, 60)
    d.ellipse([disc_x - 32, disc_y - 34, disc_x + 32, disc_y + 34], fill=(245, 205, 130))
    d.ellipse([disc_x - 12, disc_y - 12, disc_x + 12, disc_y + 12], fill=(252, 232, 180))

    def spot(n, rmin, rmax, colour, near_macula=False):
        for _ in range(n):
            if near_macula:
                a, rad = rng.uniform(0, 2 * math.pi), rng.uniform(15, 90)
                x, y = SIZE / 2 + rad * math.cos(a), SIZE / 2 + rad * math.sin(a)
            else:
                a, rad = rng.uniform(0, 2 * math.pi), rng.uniform(30, 200)
                x, y = SIZE / 2 + rad * math.cos(a), SIZE / 2 + rad * math.sin(a)
            s = rng.uniform(rmin, rmax)
            d.ellipse([x - s, y - s, x + s, y + s], fill=colour)

    if grade >= 1:
        spot(int(4 + 6 * grade), 1.5, 2.5, (110, 10, 10))           # microaneurysms
    if grade >= 2:
        spot(6 * grade, 3, 7, (125, 15, 10))                          # blot haemorrhages
        spot(5 * grade, 2, 4, (250, 230, 120), near_macula=True)      # hard exudates
    if grade >= 3:
        spot(5, 8, 12, (235, 225, 200))                               # cotton wool spots
    if grade >= 4:
        for _ in range(3):                                            # new vessels at the disc
            _vessel(d, rng, (disc_x + rng.normal(0, 20), disc_y + rng.normal(0, 20)), rng.uniform(0, 6.28), 2, 15)

    img = img.filter(ImageFilter.GaussianBlur(1.2))
    if ungradable:
        img = img.filter(ImageFilter.GaussianBlur(9))
        arr = np.asarray(img, np.float32) * 0.35
        img = Image.fromarray(arr.astype(np.uint8))
    return img
