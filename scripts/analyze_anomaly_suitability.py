#!/usr/bin/env python3
"""Analyze whether a YOLO detection dataset can support normal-vs-anomalous experiments.

The script does not modify images or labels. It reads YOLO detection labels and
classifies each image according to the class IDs present in its annotation file.
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter
from pathlib import Path
from typing import Any

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
SPLITS = ("train", "valid", "test")
CLASS_NAMES = [
    "Bad Welding",
    "Crack",
    "Excess Reinforcement",
    "Good Welding",
    "Porosity",
    "Spatters",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Count Good Welding-only, mixed, and defect-containing images."
    )
    parser.add_argument(
        "--dataset-root",
        required=True,
        type=Path,
        help="Root of the converted YOLO detection dataset.",
    )
    parser.add_argument(
        "--good-class-id",
        type=int,
        default=3,
        help="Class ID used for Good Welding (default: 3).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Where reports are saved (default: DATASET_ROOT/analysis_reports).",
    )
    return parser.parse_args()


def read_class_ids(label_path: Path) -> tuple[list[int], int, int]:
    """Return class IDs, number of malformed rows, and number of valid rows."""
    class_ids: list[int] = []
    malformed_rows = 0
    valid_rows = 0

    try:
        lines = label_path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return class_ids, 1, 0

    for line in lines:
        parts = line.strip().split()
        if not parts:
            continue
        try:
            class_id = int(float(parts[0]))
        except (ValueError, OverflowError):
            malformed_rows += 1
            continue
        class_ids.append(class_id)
        valid_rows += 1

    return class_ids, malformed_rows, valid_rows


def classify_image(class_ids: set[int], good_class_id: int, label_exists: bool) -> str:
    if not label_exists:
        return "missing_label"
    if not class_ids:
        return "no_annotations"
    if class_ids == {good_class_id}:
        return "good_only"
    if good_class_id in class_ids:
        return "mixed_good_and_defect"
    return "defect_only"


def analyze_split(
    dataset_root: Path,
    split: str,
    good_class_id: int,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    image_dir = dataset_root / split / "images"
    label_dir = dataset_root / split / "labels"
    if not image_dir.is_dir():
        raise FileNotFoundError(f"Image directory not found: {image_dir}")

    image_paths = sorted(
        path for path in image_dir.rglob("*")
        if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
    )

    category_counts: Counter[str] = Counter()
    class_object_counts: Counter[int] = Counter()
    malformed_rows_total = 0
    rows: list[dict[str, Any]] = []

    for image_path in image_paths:
        relative_image = image_path.relative_to(image_dir)
        label_path = label_dir / relative_image.with_suffix(".txt")
        label_exists = label_path.is_file()

        if label_exists:
            class_id_list, malformed_rows, valid_rows = read_class_ids(label_path)
        else:
            class_id_list, malformed_rows, valid_rows = [], 0, 0

        malformed_rows_total += malformed_rows
        class_id_set = set(class_id_list)
        for class_id in class_id_list:
            class_object_counts[class_id] += 1

        category = classify_image(class_id_set, good_class_id, label_exists)
        category_counts[category] += 1

        class_id_text = ",".join(str(value) for value in sorted(class_id_set))
        class_names_text = ", ".join(
            CLASS_NAMES[value] if 0 <= value < len(CLASS_NAMES) else f"Unknown class {value}"
            for value in sorted(class_id_set)
        )
        good_objects = sum(1 for value in class_id_list if value == good_class_id)
        defect_objects = sum(1 for value in class_id_list if value != good_class_id)

        rows.append(
            {
                "split": split,
                "image": str(relative_image).replace("\\", "/"),
                "category": category,
                "class_ids": class_id_text,
                "class_names": class_names_text,
                "object_count": valid_rows,
                "good_welding_objects": good_objects,
                "non_good_objects": defect_objects,
                "malformed_rows": malformed_rows,
            }
        )

    image_count = len(image_paths)
    summary: dict[str, Any] = {
        "image_count": image_count,
        "categories": {
            key: category_counts.get(key, 0)
            for key in (
                "good_only",
                "mixed_good_and_defect",
                "defect_only",
                "no_annotations",
                "missing_label",
            )
        },
        "class_object_counts": {
            (CLASS_NAMES[class_id] if 0 <= class_id < len(CLASS_NAMES) else f"Unknown class {class_id}"): count
            for class_id, count in sorted(class_object_counts.items())
        },
        "malformed_rows": malformed_rows_total,
    }
    return summary, rows


def main() -> int:
    args = parse_args()
    dataset_root = args.dataset_root.expanduser().resolve()
    output_dir = (args.output_dir or (dataset_root / "analysis_reports")).expanduser().resolve()

    if not dataset_root.is_dir():
        raise FileNotFoundError(f"Dataset root not found: {dataset_root}")
    if not 0 <= args.good_class_id:
        raise ValueError("--good-class-id must be zero or a positive integer.")

    all_rows: list[dict[str, Any]] = []
    split_summaries: dict[str, Any] = {}

    for split in SPLITS:
        summary, rows = analyze_split(dataset_root, split, args.good_class_id)
        split_summaries[split] = summary
        all_rows.extend(rows)

    overall_categories: Counter[str] = Counter()
    overall_class_counts: Counter[str] = Counter()
    overall_images = 0
    malformed_total = 0
    for summary in split_summaries.values():
        overall_images += summary["image_count"]
        overall_categories.update(summary["categories"])
        overall_class_counts.update(summary["class_object_counts"])
        malformed_total += summary["malformed_rows"]

    report = {
        "dataset_root": str(dataset_root),
        "good_class_id": args.good_class_id,
        "good_class_name": (
            CLASS_NAMES[args.good_class_id]
            if args.good_class_id < len(CLASS_NAMES)
            else f"Unknown class {args.good_class_id}"
        ),
        "splits": split_summaries,
        "overall": {
            "image_count": overall_images,
            "categories": {
                key: overall_categories.get(key, 0)
                for key in (
                    "good_only",
                    "mixed_good_and_defect",
                    "defect_only",
                    "no_annotations",
                    "missing_label",
                )
            },
            "class_object_counts": dict(overall_class_counts),
            "malformed_rows": malformed_total,
        },
        "notes": [
            "good_only means the annotation file contains only the Good Welding class.",
            "mixed_good_and_defect images contain Good Welding and at least one non-Good class.",
            "defect_only images contain at least one non-Good class and no Good Welding class.",
            "This is an annotation-based screening report; it does not verify that labels are visually correct.",
        ],
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "anomaly_suitability_summary.json"
    csv_path = output_dir / "anomaly_suitability_images.csv"

    json_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    fieldnames = [
        "split",
        "image",
        "category",
        "class_ids",
        "class_names",
        "object_count",
        "good_welding_objects",
        "non_good_objects",
        "malformed_rows",
    ]
    with csv_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(all_rows)

    print("\nANOMALY DATASET SUITABILITY REPORT")
    print(f"Dataset: {dataset_root}")
    print(f"Good Welding class ID: {args.good_class_id}")
    print("\nSplit summary:")
    for split, summary in split_summaries.items():
        print(f"\n[{split.upper()}] Images: {summary['image_count']}")
        for category, count in summary["categories"].items():
            print(f"  {category}: {count}")
        print(f"  malformed_rows: {summary['malformed_rows']}")

    print("\n[OVERALL]")
    print(f"  images: {overall_images}")
    for category, count in report["overall"]["categories"].items():
        print(f"  {category}: {count}")
    print("\nClass object counts:")
    for class_name, count in report["overall"]["class_object_counts"].items():
        print(f"  {class_name}: {count}")
    print(f"\nReports saved to:\n  {json_path}\n  {csv_path}")
    print("\nNOTE: Counts are based on annotations, not manual visual verification.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # Keep CLI errors clear for Windows users.
        raise SystemExit(f"ERROR: {exc}")
