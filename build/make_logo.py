#!/usr/bin/env python3
"""Gera a logo do Achar Legenda: balão de legenda + lupa.

Saídas: app/icon.png (256), app/icon.ico (multirresolução) e
~/workspace/your_files/AcharLegenda-logo.png (512, para mostrar).
"""
import os

from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = 1024


def gradient(size, top, bottom):
    img = Image.new("RGB", (size, size))
    px = img.load()
    for y in range(size):
        for x in range(size):
            t = (x + y) / (2 * (size - 1))
            px[x, y] = tuple(int(top[i] + (bottom[i] - top[i]) * t)
                             for i in range(3))
    return img


def rounded_mask(size, box, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle(box, radius=radius, fill=255)
    return mask


def draw_logo():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    bg = gradient(S, (0, 180, 162), (108, 92, 231)).convert("RGBA")
    img.paste(bg, (0, 0), rounded_mask(S, (28, 28, S - 28, S - 28), 225))
    d = ImageDraw.Draw(img, "RGBA")
    # Balão de legenda (branco, com rabinho).
    d.polygon([(300, 640), (300, 820), (520, 640)], fill=(255, 255, 255, 255))
    d.rounded_rectangle((140, 175, 780, 665), radius=115,
                        fill=(255, 255, 255, 255))
    # Linhas de texto da legenda.
    d.rounded_rectangle((225, 285, 690, 355), radius=35, fill=(11, 85, 99, 255))
    d.rounded_rectangle((225, 410, 600, 480), radius=35, fill=(0, 180, 162, 255))
    d.rounded_rectangle((225, 535, 470, 600), radius=32, fill=(255, 159, 28, 255))
    # Lupa por cima, canto inferior direito.
    cx, cy, r = 705, 705, 185
    d.line([(cx + 125, cy + 125), (905, 905)], fill=(255, 159, 28, 255),
           width=105)
    d.ellipse((905 - 52, 905 - 52, 905 + 52, 905 + 52),
              fill=(255, 159, 28, 255))
    d.ellipse((cx - r, cy - r, cx + r, cy + r),
              fill=(255, 255, 255, 70), outline=(255, 159, 28, 255), width=72)
    # Brilho da lente.
    d.arc((cx - 115, cy - 130, cx + 60, cy + 45), start=110, end=215,
          fill=(255, 255, 255, 220), width=34)
    return img


def main():
    logo = draw_logo()
    app_png = os.path.join(ROOT, "app", "icon.png")
    logo.resize((256, 256), Image.LANCZOS).save(app_png)
    ico_sizes = [(16, 16), (20, 20), (24, 24), (32, 32), (40, 40),
                 (48, 48), (64, 64), (128, 128), (256, 256)]
    logo.save(os.path.join(ROOT, "app", "icon.ico"),
              format="ICO", sizes=ico_sizes)
    out_dir = os.path.expanduser("~/workspace/your_files")
    os.makedirs(out_dir, exist_ok=True)
    logo.resize((512, 512), Image.LANCZOS).save(
        os.path.join(out_dir, "AcharLegenda-logo.png"))
    print("logo ok:", app_png)


if __name__ == "__main__":
    main()
