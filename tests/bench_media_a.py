from __future__ import annotations

import io
import json
from pathlib import Path

import numpy as np
from fontTools.ttLib import woff2
from PIL import Image, ImageDraw, ImageFont

from tests.fixtures_3d import Glb

FONTS = Path(__file__).resolve().parents[1] / "web" / "runtime" / "fonts"
ASSETS = Path(__file__).resolve().parents[1] / "examples" / "media"


def font(name: str, size: int, weight: int | None = None) -> ImageFont.FreeTypeFont:
    buf = io.BytesIO()
    woff2.decompress(io.BytesIO((FONTS / name).read_bytes()), buf)
    buf.seek(0)
    f = ImageFont.truetype(buf, size)
    if weight:
        f.set_variation_by_axes([weight])
    return f


BOX_FACE = ("#f6b93b", [("新品音箱", 0.08, 700), ("全线", 0.215, 900), ("本周", 0.215, 900), ("上架", 0.215, 900)])


def box_face(size: int = 1024) -> Image.Image:
    bg, lines = BOX_FACE
    im = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(im)
    y = size * 0.08
    for text, h, w in lines:
        f = font("NotoSansSC-GB2312.woff2", round(size * h))
        c = "#ffffff" if h > 0.1 else "#1b1b1d"
        d.text((size * 0.1, y), text, font=f, fill=c, stroke_width=round(size * h * 0.045 * (w - 400) / 500),
               stroke_fill=c)
        y += size * h * (1.08 if h > 0.1 else 1.7)
    return im


def box_glb(path: Path, side: str = "#e03a3e", face: Image.Image | None = None, labels: bool = False) -> Path:
    g = Glb()
    face = face or box_face()
    names = ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]
    nodes = []
    for k, (axis, sign) in enumerate((a, s) for a in range(3) for s in (1, -1)):
        n = [0.0, 0.0, 0.0]
        n[axis] = float(sign)
        right = {0: [0, 0, -sign], 1: [1, 0, 0], 2: [sign, 0, 0]}[axis]
        up = {0: [0, 1, 0], 1: [0, 0, -sign], 2: [0, 1, 0]}[axis]
        c = np.array(n) * 0.5
        pos, uv = [], []
        for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            pos.append(c + 0.5 * a * np.array(right) + 0.5 * b * np.array(up))
            uv.append([(a + 1) / 2, 1 - (b + 1) / 2])
        pos = np.array(pos, np.float32)
        attrs = {"POSITION": g.acc(pos, "VEC3", 34962, True), "NORMAL": g.acc(np.array([n] * 4, np.float32), "VEC3", 34962),
                 "TEXCOORD_0": g.acc(np.array(uv, np.float32), "VEC2", 34962)}
        ind = g.acc(np.array([0, 1, 2, 0, 2, 3], np.uint32), "SCALAR", 34963)
        if labels:
            im = Image.new("RGB", (256, 256), ["#c33", "#3c3", "#33c", "#cc3", "#3cc", "#c3c"][k])
            dd = ImageDraw.Draw(im)
            dd.text((40, 60), names[k], font=font("inter-latin-wght-normal.woff2", 110, 800), fill="white")
            dd.polygon([(128, 8), (100, 40), (156, 40)], fill="white")
            mat = {"pbrMetallicRoughness": {"baseColorTexture": {"index": g.image(im)}, "metallicFactor": 0.0,
                                            "roughnessFactor": 0.7}}
        elif axis == 1 and sign == 1:
            mat = {"pbrMetallicRoughness": {"baseColorTexture": {"index": g.image(face.rotate(180))}, "metallicFactor": 0.0,
                                            "roughnessFactor": 0.75}}
        else:
            col = side if axis == 2 else BOX_FACE[0]
            rgb = [int(col[i:i + 2], 16) / 255 for i in (1, 3, 5)]
            mat = {"pbrMetallicRoughness": {"baseColorFactor": [x ** 2.2 for x in rgb] + [1.0], "metallicFactor": 0.0,
                                            "roughnessFactor": 0.75}}
        g.doc["materials"].append(mat)
        g.doc["meshes"].append({"primitives": [{"attributes": attrs, "indices": ind, "material": k}]})
        g.doc["nodes"].append({"mesh": k, "name": names[k]})
        nodes.append(k)
    g.doc["scenes"][0]["nodes"] = nodes
    return g.write(path)


CARDS = [("晨港", "第一站 · 渔船出海前"), ("秋路", "第二站 · 山间公路"), ("峡谷", "第三站 · 入夜扎营")]


def card(title: str, sub: str, w: int = 650, h: int = 260) -> Image.Image:
    im = Image.new("RGB", (w, h), "#f7f4ee")
    d = ImageDraw.Draw(im)
    f = font("NotoSansSC-GB2312.woff2", 112)
    d.text((44, 18), title, font=f, fill="#1d1a18", stroke_width=3, stroke_fill="#1d1a18")
    d.text((48, 172), sub, font=font("NotoSansSC-GB2312.woff2", 40), fill="#6b625a")
    d.rectangle((w - 40, 30, w - 34, h - 30), fill="#c0452f")
    return im


def bg_scale(img: np.ndarray, ref: np.ndarray, lo: float = 0.98, hi: float = 1.08, step: float = 0.0025) -> float:
    a = Image.fromarray(img).convert("L").resize((img.shape[1] // 2, img.shape[0] // 2))
    r = Image.fromarray(ref).convert("L").resize(a.size)
    w, h = a.size
    tgt = np.asarray(a, float)[h // 8:-h // 8, w // 8:-w // 8]
    best, bs = None, 1.0
    for s in np.arange(lo, hi + 1e-9, step):
        z = r.resize((round(w * s), round(h * s)), Image.BILINEAR)
        x0, y0 = (z.size[0] - w) // 2, (z.size[1] - h) // 2
        zz = np.asarray(z.crop((x0, y0, x0 + w, y0 + h)), float)[h // 8:-h // 8, w // 8:-w // 8]
        d = np.abs(zz - tgt).mean()
        if best is None or d < best:
            best, bs = d, float(s)
    return bs


def write_bench_media_a(folder: Path) -> list[Path]:
    folder.mkdir(parents=True, exist_ok=True)
    out = [box_glb(folder / "c2v_box.glb")]
    for k, (t, sub) in enumerate(CARDS):
        out.append(folder / f"c2v_photo_card_{k + 1}.png")
        card(t, sub).save(out[-1])
    for f in sorted(ASSETS.glob("c2v_*")):
        out.append(folder / f.name)
        out[-1].write_bytes(f.read_bytes())
    return out


B05_VALUES_B = json.loads('''{"race": {"labels": ["2019", "2020", "2021", "2022", "2023", "2024", "2025"], "series": [
 {"name": "临江", "values": [3.2, 4.1, 6.8, 9.9, 12.4, 15.0, 17.2]},
 {"name": "北岭", "values": [5.6, 6.3, 7.0, 8.2, 9.1, 10.4, 11.0]},
 {"name": "东湾", "values": [1.8, 3.9, 5.2, 8.8, 13.6, 16.1, 21.4]},
 {"name": "南浦", "values": [4.4, 5.8, 8.1, 9.5, 10.2, 12.9, 14.6]},
 {"name": "西塘", "values": [2.5, 2.9, 3.6, 5.1, 7.7, 11.8, 18.9]},
 {"name": "青石", "values": [0.9, 1.6, 2.8, 4.0, 6.2, 9.4, 12.5]}]},
 "bars": {"labels": ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"],
  "series": [{"name": "新增", "values": [140, 180, 260, 310, 290, 350, 420, 610, 480, 440, 520, 560]}]},
 "rate": {"labels": ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"],
  "series": [{"name": "利用率", "values": [62, 60, 64, 66, 65, 69, 72, 81, 76, 74, 75, 78]}]},
 "total": 4560, "raceTitle": "六座城市的换电站", "barsTitle": "2025 年各月新增换电站", "unit": "座"}''')
