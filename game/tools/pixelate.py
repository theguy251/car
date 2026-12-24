#!/usr/bin/env python3
"""Turn photographs into Padkos pixel art: cars, roadside things and the horizon.

    python3 tools/pixelate.py sprite photo.jpg public/cars/toyota-vitz.png --width 84 --outline --model isnet.onnx
    python3 tools/pixelate.py thing photo.jpg public/places/windpump.png --width 62 --solid .33 --model isnet.onnx
    python3 tools/pixelate.py horizon photo.jpg public/places/karoo.png --width 480 --crop 0 .1 1 .7 --sky .25 --land .8

`sprite` cuts out the main thing in the photo and brings it down to --width game pixels. `thing` does the same for what
stands along the road, in every size it is seen at: each size is made from the photo, so the scene never has to scale a
picture. `horizon` takes the sky away and leaves the land. All write a PNG with a palette, 8 bits a pixel, no row filters, colour 0 see-through: that is the one
kind of PNG that public/js/scene.js reads. Check every result by eye, at 4x.

Needs Pillow and numpy; `sprite` and `thing` also need onnxruntime and a cut-out model: IS-Net general use (isnet-general-use.onnx
from the rembg project, 170 MB, so it isn't in the repo). A photo that is cut out already (a PNG with alpha) needs neither.

A new car in three steps: a front three-quarter photo of at least 900 px with a free licence; the first command above;
its title, page, artist and licence in the credits.
"""
import argparse
import struct
import zlib
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

INK = (27, 23, 48)
BAYER = np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) / 16 - 0.47
_session = None


def cut(im, model):
    """The main thing in the picture, with everything else see-through, cropped to its edges."""
    global _session
    if _session is None:
        import onnxruntime
        _session = onnxruntime.InferenceSession(str(model), providers=["CPUExecutionProvider"])
    a = np.asarray(im.convert("RGB").resize((1024, 1024), Image.BILINEAR), np.float32)
    a = a / max(a.max(), 1e-6) - 0.5
    mask = _session.run(None, {_session.get_inputs()[0].name: a.transpose(2, 0, 1)[None]})[0][0, 0]
    mask = (mask - mask.min()) / max(mask.max() - mask.min(), 1e-6)
    alpha = Image.fromarray((mask * 255).astype("uint8")).resize(im.size, Image.LANCZOS)
    out = im.convert("RGB")
    out.putalpha(alpha)
    return out.crop(alpha.point(lambda v: 255 * (v > 90)).getbbox())


def crop(im, box):
    """Crop to a box given as fractions of the width and height."""
    w, h = im.size
    return im.crop((round(box[0] * w), round(box[1] * h), round(box[2] * w), round(box[3] * h)))


def grade(im, colour=1.3, contrast=1.15, light=1.0, tint=(1, 1, 1)):
    """A little more of everything, because a small picture looks greyer than a big one. `tint` corrects a colour cast."""
    alpha = im.getchannel("A") if im.mode == "RGBA" else None
    a = (np.asarray(im.convert("RGB"), np.float32) * np.array(tint)).clip(0, 255).astype("uint8")
    out = ImageEnhance.Contrast(ImageEnhance.Color(Image.fromarray(a)).enhance(colour)).enhance(contrast)
    out = ImageEnhance.Brightness(out).enhance(light)
    if alpha:
        out.putalpha(alpha)
    return out


def shrink(im, w, h=None, solid=0.5, sharp=90):
    """Average down to game pixels. Only visible pixels count, so the old background doesn't bleed into the edge.
    A pixel stays if more than `solid` of it was visible: lower that for thin things such as a windpump."""
    im = im.convert("RGBA")
    h = h or max(1, round(im.height * w / im.width))
    a = np.asarray(im, np.float32)
    a[..., :3] *= a[..., 3:] / 255
    small = np.stack([np.asarray(Image.fromarray(a[..., i]).resize((w, h), Image.BOX)) for i in range(4)], -1)
    on = small[..., 3] > solid * 255
    p = np.pad(on, 1).astype(int)
    on &= sum(np.roll(p, (y, x), (0, 1)) for y in (-1, 0, 1) for x in (-1, 0, 1))[1:-1, 1:-1] > 2  # no lone specks
    rgb = small[..., :3] / np.maximum(small[..., 3:] / 255, 1e-3)
    if sharp:
        rgb = np.asarray(Image.fromarray(rgb.clip(0, 255).astype("uint8")).filter(ImageFilter.UnsharpMask(1, sharp, 2)), np.float32)
    return rgb, on


def pixels(rgb, on, colors=22, dither=0, outline=False):
    """Few colours, hard edges: a palette image whose colour 0 is see-through."""
    if outline:
        rgb, on = np.pad(rgb, ((1, 1), (1, 1), (0, 0))), np.pad(on, 1)
    h, w = on.shape
    seen = rgb[on].clip(0, 255).astype("uint8")
    pal = Image.fromarray(seen[None]).quantize(colors, method=Image.MEDIANCUT, dither=Image.NONE)
    if dither:
        rgb = rgb + np.tile(BAYER, (h // 4 + 1, w // 4 + 1))[:h, :w, None] * dither
    q = np.asarray(Image.fromarray(rgb.clip(0, 255).astype("uint8")).quantize(palette=pal, dither=Image.NONE)) + 1
    table = [(0, 0, 0)] + np.array((pal.getpalette() + [0] * 768)[:colors * 3]).reshape(-1, 3).tolist()
    q = np.where(on, q, 0).astype("uint8")
    if outline:
        ring = (np.roll(on, 1, 0) | np.roll(on, -1, 0) | np.roll(on, 1, 1) | np.roll(on, -1, 1)) & ~on
        q[ring] = len(table)
        table.append(INK)
    out = Image.fromarray(q, "P")
    out.putpalette([v for c in table for v in c])
    return out


def save(im, path):
    """Written by hand, because Pillow packs small palettes into fewer bits and may filter rows."""
    a, pal = np.asarray(im), bytes(im.getpalette())
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + r.tobytes() for r in a)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", im.width, im.height, 8, 3, 0, 0, 0))
                           + chunk(b"PLTE", pal[:(int(a.max()) + 1) * 3]) + chunk(b"tRNS", b"\0")
                           + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def same_size(im, w, area=2600):
    """The width for a car, at most w. A car photographed from close by or from the front would look huge next to the
    others, so no silhouette covers more than `area` pixels at a width of 84."""
    covered = (np.asarray(im.getchannel("A")) > 127).mean() * im.height / im.width  # with the width as 1
    return round(w * min(1, (area / 84 ** 2 / covered) ** 0.5))


def sprite(im, w, colors=22, solid=0.5, outline=False, **look):
    """A cut-out picture (RGBA) as a sprite, w game pixels wide."""
    return pixels(*shrink(grade(im, **look), w, solid=solid), colors=colors, outline=outline)


def sizes(im, w, colors=22, solid=0.5, sharp=90, tidy=lambda rgb, on: (rgb, on), outline=False, **look):
    """One sheet with the same sprite in every size, each 0.82 of the one before, down to 3 pixels high. They stand side by
    side on the top edge, and each is followed by a column in the last colour of the palette. `outline` as on the cars."""
    im, h, parts = grade(im, **look), im.height * w / im.width, []
    while not parts or h >= 2.5:
        parts.append(tidy(*shrink(im, max(1, round(w)), max(1, round(h)), solid=max(0.2, solid * 0.95 ** len(parts)), sharp=sharp)))
        if outline and h >= 14:
            c, o = np.pad(parts[-1][0], ((1, 1), (1, 1), (0, 0))), np.pad(parts[-1][1], 1)
            ring = (np.roll(o, 1, 0) | np.roll(o, -1, 0) | np.roll(o, 1, 1) | np.roll(o, -1, 1)) & ~o
            c[ring] = INK
            parts[-1] = c, o | ring
        w, h = w * 0.82, h * 0.82
    wide, high = sum(on.shape[1] + 1 for _, on in parts), len(parts[0][1])
    rgb, on, x, ends = np.zeros((high, wide, 3), np.float32), np.zeros((high, wide), bool), 0, []
    for c, o in parts:
        rgb[:o.shape[0], x:x + o.shape[1]], on[:o.shape[0], x:x + o.shape[1]] = c, o
        x += o.shape[1] + 1
        ends.append(x - 1)
    out = pixels(rgb, on, colors)
    a, table = np.asarray(out).copy(), out.getpalette()[:(colors + 1) * 3]
    a[:, ends] = colors + 1
    out = Image.fromarray(a, "P")
    out.putpalette(table + [255, 0, 255])
    return out


def land(im, sky=0.25, ground=0.8, holes=False, bias=1.0, steps=6, at=480):
    """The picture without its sky. Learns the sky's colours from the rows above `sky` and the land's from those below
    `ground` (fractions of the height), then drops whatever looks like sky and hangs together with the top edge.
    `holes` also drops the sky between the leaves of a tree, `bias` above 1 takes more, `at` is the width it works at."""
    small = im.convert("RGB").resize((at, round(im.height * at / im.width)), Image.BOX)
    a = np.asarray(small if holes else small.filter(ImageFilter.MedianFilter(3)), np.float32)
    h, w, _ = a.shape

    def colours(rows):
        q = Image.fromarray(rows.astype("uint8")).quantize(steps, method=Image.MEDIANCUT)
        return np.array(q.getpalette()[:steps * 3], np.float32).reshape(-1, 3)

    def near(cs):
        return np.min([((a - c) ** 2 * (1, 1, 1.4)).sum(-1) for c in cs], 0)

    seen = like = near(colours(a[:round(sky * h)])) < bias * near(colours(a[round(ground * h):]))
    if not holes:  # let the sky run down and sideways from the top until it meets the land
        seen = np.zeros((h, w), bool)
        seen[0] = like[0]
        while True:
            grown = seen.copy()
            grown[1:] |= seen[:-1]; grown[:-1] |= seen[1:]; grown[:, 1:] |= seen[:, :-1]; grown[:, :-1] |= seen[:, 1:]
            grown &= like
            if (grown == seen).all():
                break
            seen = grown
    keep = Image.fromarray(((~seen) * 255).astype("uint8"))
    if not holes:
        keep = keep.filter(ImageFilter.MedianFilter(5)).filter(ImageFilter.MinFilter(3))  # and a hair less, against bright rims
    out = im.convert("RGB")
    out.putalpha(keep.resize(im.size, Image.BICUBIC))
    return out


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("kind", choices=["sprite", "thing", "horizon"])
    p.add_argument("photo")
    p.add_argument("out")
    p.add_argument("--width", type=int, default=84, help="in game pixels, without the outline")
    p.add_argument("--colors", type=int, default=22)
    p.add_argument("--crop", type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"), help="fractions, taken first")
    p.add_argument("--solid", type=float, default=0.5, help="lower keeps more of thin parts")
    p.add_argument("--outline", action="store_true", help="for cars: one dark pixel around it, and the same size to the eye as the others")
    p.add_argument("--model", default="isnet.onnx", help="path of the cut-out model")
    p.add_argument("--sky", type=float, default=0.25, help="horizon: everything above this is sky")
    p.add_argument("--land", type=float, default=0.8, help="horizon: everything below this is land")
    o = p.parse_args()
    im = Image.open(o.photo)
    if o.crop:
        im = crop(im, o.crop)
    if o.kind != "horizon":
        if im.mode != "RGBA":
            im = cut(im, o.model)
        if o.outline:
            o.width = same_size(im, o.width)
        out = sprite(im, o.width, o.colors, o.solid, o.outline) if o.kind == "sprite" else sizes(im, o.width, o.colors, o.solid, outline=o.outline)
    else:
        out = pixels(*shrink(grade(land(im, o.sky, o.land)), o.width), colors=o.colors, dither=14)
    save(out, o.out)
    print(o.out, out.size)


if __name__ == "__main__":
    main()
