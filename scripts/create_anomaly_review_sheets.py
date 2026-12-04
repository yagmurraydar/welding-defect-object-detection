#!/usr/bin/env python3
"""Create deterministic visual review sheets for anomaly-detection candidates.

Reads the CSV produced by analyze_anomaly_suitability.py and the YOLO labels.
Does not modify the dataset. Outputs contact sheets under analysis_reports/visual_review.
"""
from __future__ import annotations

import argparse
import csv
import random
from pathlib import Path
from typing import Iterable

from PIL import Image, ImageDraw, ImageFont

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
CLASS_NAMES = [
    "Bad Welding",
    "Crack",
    "Excess Reinforcement",
    "Good Welding",
    "Porosity",
    "Spatters",
]
# Distinct outlines for six classes; visual aid only.
CLASS_COLORS = ["#E53935", "#8E24AA", "#FB8C00", "#43A047", "#1E88E5", "#FDD835"]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Create contact sheets for anomaly label review.")
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--report-csv", type=Path, default=None)
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--samples-per-category", type=int, default=8,
                        help="Number of images sampled per split/category (default: 8).")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--tile-width", type=int, default=360)
    parser.add_argument("--tile-height", type=int, default=280)
    return parser.parse_args()


def read_rows(csv_path: Path) -> list[dict[str, str]]:
    with csv_path.open("r", newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def load_font(size: int = 14):
    try:
        return ImageFont.truetype("arial.ttf", size)
    except OSError:
        return ImageFont.load_default()


def draw_labels(image: Image.Image, label_path: Path) -> Image.Image:
    image = image.convert("RGB")
    draw = ImageDraw.Draw(image)
    if not label_path.is_file():
        return image
    try:
        lines = label_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return image
    width, height = image.size
    font = load_font(12)
    for line in lines:
        parts = line.split()
        if len(parts) != 5:
            continue
        try:
            class_id = int(float(parts[0]))
            cx, cy, bw, bh = map(float, parts[1:])
        except (ValueError, OverflowError):
            continue
        if not (0 <= class_id < len(CLASS_NAMES)):
            continue
        x1 = max(0, int((cx - bw / 2) * width))
        y1 = max(0, int((cy - bh / 2) * height))
        x2 = min(width - 1, int((cx + bw / 2) * width))
        y2 = min(height - 1, int((cy + bh / 2) * height))
        color = CLASS_COLORS[class_id]
        draw.rectangle((x1, y1, x2, y2), outline=color, width=max(2, width // 250))
        label = CLASS_NAMES[class_id]
        tb = draw.textbbox((0, 0), label, font=font)
        label_h = tb[3] - tb[1] + 4
        label_w = tb[2] - tb[0] + 6
        label_y = max(0, y1 - label_h)
        draw.rectangle((x1, label_y, min(width, x1 + label_w), label_y + label_h), fill=color)
        draw.text((x1 + 3, label_y + 1), label, fill="black", font=font)
    return image


def fit_image(image: Image.Image, box: tuple[int, int]) -> Image.Image:
    image = image.copy()
    image.thumbnail(box, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", box, "white")
    x = (box[0] - image.width) // 2
    y = (box[1] - image.height) // 2
    canvas.paste(image, (x, y))
    return canvas


def make_sheet(
    dataset_root: Path,
    rows: list[dict[str, str]],
    split: str,
    category: str,
    output_path: Path,
    samples: int,
    seed: int,
    tile_width: int,
    tile_height: int,
) -> int:
    candidates = [r for r in rows if r.get("split") == split and r.get("category") == category]
    rng = random.Random(f"{seed}-{split}-{category}")
    chosen = candidates if len(candidates) <= samples else rng.sample(candidates, samples)
    if not chosen:
        return 0

    columns = 2
    rows_count = (len(chosen) + columns - 1) // columns
    header_h = 36
    caption_h = 34
    canvas = Image.new(
        "RGB",
        (columns * tile_width, header_h + rows_count * (tile_height + caption_h)),
        "#F2F2F2",
    )
    draw = ImageDraw.Draw(canvas)
    title_font = load_font(18)
    caption_font = load_font(12)
    draw.text((12, 8), f"{split.upper()} | {category} | {len(chosen)} / {len(candidates)} sampled", fill="black", font=title_font)

    image_dir = dataset_root / split / "images"
    label_dir = dataset_root / split / "labels"
    for index, row in enumerate(chosen):
        rel_image = Path(row["image"])
        image_path = image_dir / rel_image
        label_path = label_dir / rel_image.with_suffix(".txt")
        try:
            with Image.open(image_path) as opened:
                image = draw_labels(opened, label_path)
        except (OSError, ValueError) as exc:
            image = Image.new("RGB", (tile_width, tile_height), "#DDDDDD")
            ImageDraw.Draw(image).text((8, 8), f"Could not open image\n{image_path.name}\n{exc}", fill="black")
        preview = fit_image(image, (tile_width - 12, tile_height - 12))
        col = index % columns
        row_i = index // columns
        x = col * tile_width + 6
        y = header_h + row_i * (tile_height + caption_h) + 6
        canvas.paste(preview, (x, y))
        caption = f"{split}/{rel_image.name} | objects={row.get('object_count', '?')}"
        draw.text((x, y + tile_height - 2), caption[:62], fill="black", font=caption_font)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(output_path, quality=92)
    return len(chosen)


def main() -> int:
    args = parse_args()
    if args.samples_per_category < 1:
        raise ValueError("--samples-per-category must be at least 1")
    root = args.dataset_root.expanduser().resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Dataset directory not found: {root}")
    report_csv = (args.report_csv or root / "analysis_reports" / "anomaly_suitability_images.csv").expanduser().resolve()
    if not report_csv.is_file():
        raise FileNotFoundError(f"Report CSV not found: {report_csv}")
    output_dir = (args.output_dir or root / "analysis_reports" / "visual_review").expanduser().resolve()
    rows = read_rows(report_csv)

    print("ANOMALY CANDIDATE VISUAL REVIEW")
    print(f"Dataset: {root}")
    print(f"CSV: {report_csv}")
    print(f"Output: {output_dir}")
    total = 0
    for split in ("train", "valid", "test"):
        for category in ("good_only", "mixed_good_and_defect", "defect_only"):
            filename = f"{split}_{category}.jpg"
            count = make_sheet(
                root, rows, split, category, output_dir / filename,
                args.samples_per_category, args.seed, args.tile_width, args.tile_height,
            )
            if count:
                total += count
                print(f"Created: {filename} ({count} images)")
            else:
                print(f"Skipped: {filename} (no candidates)")
    print(f"\nDone. {total} image previews created.")
    print("The source dataset and annotations were not modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
