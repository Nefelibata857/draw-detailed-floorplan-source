"""Compare source-image edges with a DXF rasterized in source coordinates."""

import argparse
import json
import sys
from pathlib import Path

import ezdxf
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from render import Plan


def render_aligned(doc, plan, size):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from ezdxf.addons.drawing import Frontend, RenderContext
    from ezdxf.addons.drawing.config import BackgroundPolicy, Configuration
    from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

    width, height = size
    dpi = 128
    fig = Figure(figsize=(width / dpi, height / dpi), dpi=dpi, facecolor="white")
    canvas = FigureCanvasAgg(fig)
    ax = fig.add_axes([0, 0, 1, 1])
    config = Configuration(background_policy=BackgroundPolicy.WHITE)
    Frontend(RenderContext(doc), MatplotlibBackend(ax), config=config).draw_layout(
        doc.modelspace(), finalize=False
    )
    x0, y0 = plan.xy((0, 0))
    x1, y1 = plan.xy(size)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y1, y0)
    ax.set_aspect("equal", adjustable="box")
    ax.set_axis_off()
    canvas.draw()
    image = Image.fromarray(np.asarray(canvas.buffer_rgba())).convert("RGB")
    if image.size != size:
        raise RuntimeError(f"Incorrect raster size: {image.size}, expected {size}")
    return image


def edge_mask(image):
    gray = image.convert("L").filter(ImageFilter.GaussianBlur(0.65))
    high = np.asarray(gray.filter(ImageFilter.MaxFilter(3)), dtype=np.int16)
    low = np.asarray(gray.filter(ImageFilter.MinFilter(3)), dtype=np.int16)
    return high - low >= 16


def near(mask, radius):
    return np.asarray(Image.fromarray(mask.astype(np.uint8) * 255)
                      .filter(ImageFilter.MaxFilter(2 * radius + 1))) != 0


def measure(source, cad, source_hit, cad_hit):
    source_count = int(source.sum())
    cad_count = int(cad.sum())
    recall = int(source_hit.sum()) / source_count if source_count else None
    precision = int(cad_hit.sum()) / cad_count if cad_count else None
    score = None
    if source_count or cad_count:
        recall_value = recall or 0
        precision_value = precision or 0
        total = recall_value + precision_value
        score = 2 * recall_value * precision_value / total if total else 0
    return {"source_edges": source_count, "cad_edges": cad_count,
            "source_coverage": recall, "cad_coverage": precision, "edge_f1": score}


def compare(source, candidate, crop, radius, columns, rows):
    source_edges = edge_mask(source)
    cad_edges = edge_mask(candidate)
    source_hit = source_edges & near(cad_edges, radius)
    cad_hit = cad_edges & near(source_edges, radius)
    left, top, right, bottom = crop
    boxes = []
    for row in range(rows):
        for col in range(columns):
            x = left + (right - left) * col // columns
            y = top + (bottom - top) * row // rows
            x2 = left + (right - left) * (col + 1) // columns
            y2 = top + (bottom - top) * (row + 1) // rows
            boxes.append([x, y, x2, y2])

    def region(box):
        x, y, x2, y2 = box
        area = np.s_[y:y2, x:x2]
        return {"bbox": list(box), **measure(source_edges[area], cad_edges[area],
                                            source_hit[area], cad_hit[area])}

    tiles = [region(box) for box in boxes]
    scored_tiles = [tile for tile in tiles if tile["edge_f1"] is not None]
    scored_tiles.sort(key=lambda tile: tile["edge_f1"])
    overall = region(crop)
    result = {"image_size": list(source.size), "crop": list(crop), "tolerance_px": radius,
              "edge_threshold": 16, "target": 0.98, "overall": overall,
              "mean_tile_f1": float(np.mean([tile["edge_f1"] for tile in scored_tiles])) if scored_tiles else None,
              "tiles_worst_first": scored_tiles}
    result["raster_target_met"] = bool(scored_tiles) and all(
        row[key] is not None and row[key] >= result["target"]
        for row in [overall, *scored_tiles] for key in ("source_coverage", "cad_coverage")
    )
    overlay = np.full((*source_edges.shape, 3), 249, dtype=np.uint8)
    overlay[source_hit | cad_hit] = (156, 156, 156)
    overlay[source_edges & ~source_hit] = (200, 41, 36)
    overlay[cad_edges & ~cad_hit] = (20, 95, 188)
    return result, Image.fromarray(overlay).crop(crop)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dxf", type=Path)
    parser.add_argument("frame_json", type=Path)
    parser.add_argument("output_prefix", type=Path)
    parser.add_argument("--crop", nargs=4, type=int, metavar=("L", "T", "R", "B"))
    parser.add_argument("--radius", default=2, type=int, choices=(1, 2, 3))
    parser.add_argument("--grid", nargs=2, type=int, default=(4, 4), metavar=("COLS", "ROWS"))
    argv = sys.argv[1:]
    args = parser.parse_args(argv[1:] if argv[:1] == ["compare-reference"] else argv)
    with Image.open(args.source) as image:
        source = ImageOps.exif_transpose(image).convert("RGB")
    crop = args.crop or (0, 0, *source.size)
    left, top, right, bottom = crop
    if not (0 <= left < right <= source.width and 0 <= top < bottom <= source.height
            and 1 <= args.grid[0] <= right - left and 1 <= args.grid[1] <= bottom - top):
        parser.error("Crop and grid must fit within the source image.")
    frame = json.loads(args.frame_json.read_text(encoding="utf-8-sig"))
    doc = ezdxf.readfile(args.dxf)
    plan = Plan({key: frame[key] for key in ("origin", "scale") if key in frame})
    if doc.units != plan.doc.units:
        parser.error("Drawing units differ from the frozen source frame.")
    candidate = render_aligned(doc, plan, source.size)
    report, overlay = compare(source, candidate, crop, args.radius, *args.grid)
    report["source"] = str(args.source)
    report["dxf"] = str(args.dxf)
    report["frame_json"] = str(args.frame_json)
    report["scope"] = "Grayscale raster edges only. Verify semantic geometry independently."
    prefix = str(args.output_prefix)
    args.output_prefix.parent.mkdir(parents=True, exist_ok=True)
    candidate.save(prefix + "_对齐.png")
    if args.crop:
        candidate.crop(crop).save(prefix + "_局部对齐.png")
    overlay.save(prefix + "_差异.png")
    Path(prefix + "_复刻检查.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({key: value for key, value in report.items() if key != "tiles_worst_first"}, ensure_ascii=True))


if __name__ == "__main__":
    main()
