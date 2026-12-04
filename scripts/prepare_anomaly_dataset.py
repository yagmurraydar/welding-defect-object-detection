#!/usr/bin/env python3
"""Prepare a separate image-level anomaly-detection dataset from YOLO labels.

The source dataset is never modified. Only Good-Welding-only images from the
training split are copied into train/good. Validation and test images are
copied into good/defect folders using the original split assignment.
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp", ".tif", ".tiff", ".webp"}
SPLITS = ("train", "valid", "test")
GOOD_CLASS_ID = 3
CLASS_NAMES = {
    0: "Bad Welding",
    1: "Crack",
    2: "Excess Reinforcement",
    3: "Good Welding",
    4: "Porosity",
    5: "Spatters",
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Copy a YOLO dataset into a normal/defect image-level anomaly dataset."
    )
    parser.add_argument(
        "--dataset-root",
        required=True,
        type=Path,
        help="Converted YOLO dataset root containing train/valid/test images and labels.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Output directory (default: sibling folder named 'Weld quality inspection.anomaly').",
    )
    parser.add_argument(
        "--good-class-id",
        type=int,
        default=GOOD_CLASS_ID,
        help="Good Welding class ID (default: 3).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Delete and recreate the output directory if it already exists. Use carefully.",
    )
    return parser.parse_args()


def read_class_ids(label_path: Path) -> tuple[set[int], int]:
    class_ids: set[int] = set()
    malformed = 0
    try:
        lines = label_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise RuntimeError(f"Could not read label file: {label_path}") from exc

    for line_number, line in enumerate(lines, start=1):
        parts = line.strip().split()
        if not parts:
            continue
        try:
            # YOLO class IDs are integer-valued. Be tolerant of '3.0' strings.
            value = float(parts[0])
            class_id = int(value)
            if value != class_id or class_id not in CLASS_NAMES:
                raise ValueError
        except (ValueError, OverflowError):
            malformed += 1
            continue
        class_ids.add(class_id)
    return class_ids, malformed


def image_category(class_ids: set[int], good_class_id: int) -> str:
    if not class_ids:
        return "no_annotations"
    if class_ids == {good_class_id}:
        return "good_only"
    if good_class_id in class_ids:
        return "mixed_good_and_defect"
    return "defect_only"


def destination_group(split: str, category: str) -> tuple[str, str] | None:
    """Return (output split, output class) or None for intentionally unused images."""
    if split == "train":
        if category == "good_only":
            return "train", "good"
        return None
    if split in {"valid", "test"}:
        if category == "good_only":
            return split, "good"
        if category in {"mixed_good_and_defect", "defect_only"}:
            return split, "defect"
    return None


def inspect_and_copy(
    dataset_root: Path,
    output_dir: Path,
    good_class_id: int,
) -> tuple[dict[str, Any], list[dict[str, str]]]:
    counts: dict[str, Counter[str]] = {split: Counter() for split in SPLITS}
    manifest_rows: list[dict[str, str]] = []
    selected_counts: Counter[str] = Counter()
    seen_destinations: set[Path] = set()

    for source_split in SPLITS:
        image_dir = dataset_root / source_split / "images"
        label_dir = dataset_root / source_split / "labels"
        if not image_dir.is_dir() or not label_dir.is_dir():
            raise FileNotFoundError(
                f"Expected both image and label directories for '{source_split}':\n"
                f"  {image_dir}\n  {label_dir}"
            )

        image_paths = sorted(
            path for path in image_dir.rglob("*")
            if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
        )
        if not image_paths:
            raise RuntimeError(f"No images found in: {image_dir}")

        for image_path in image_paths:
            relative_image = image_path.relative_to(image_dir)
            label_path = label_dir / relative_image.with_suffix(".txt")
            if not label_path.is_file():
                raise RuntimeError(f"Missing label for image: {image_path}\nExpected: {label_path}")

            class_ids, malformed = read_class_ids(label_path)
            if malformed:
                raise RuntimeError(f"Malformed YOLO rows ({malformed}) in: {label_path}")
            category = image_category(class_ids, good_class_id)
            if category == "no_annotations":
                raise RuntimeError(f"Image has no class annotations: {image_path}")

            counts[source_split][category] += 1
            group = destination_group(source_split, category)
            if group is None:
                continue

            output_split, output_class = group
            destination = output_dir / output_split / output_class / relative_image
            resolved_destination = destination.resolve()
            if resolved_destination in seen_destinations:
                raise RuntimeError(f"Output filename collision: {destination}")
            seen_destinations.add(resolved_destination)
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(image_path, destination)
            selected_counts[f"{output_split}/{output_class}"] += 1

            expected_label = "normal" if output_class == "good" else "anomalous"
            manifest_rows.append(
                {
                    "output_split": output_split,
                    "output_class": output_class,
                    "expected_label": expected_label,
                    "source_split": source_split,
                    "source_category": category,
                    "image_relative_path": relative_image.as_posix(),
                    "source_image": str(image_path),
                    "source_label": str(label_path),
                    "class_ids": ",".join(str(value) for value in sorted(class_ids)),
                    "class_names": ", ".join(CLASS_NAMES[value] for value in sorted(class_ids)),
                }
            )

    expected = {
        "train/good": 0,
        "valid/good": 0,
        "valid/defect": 0,
        "test/good": 0,
        "test/defect": 0,
    }
    expected.update({key: int(value) for key, value in selected_counts.items()})

    report = {
        "source_dataset": str(dataset_root),
        "output_dataset": str(output_dir),
        "good_welding_class_id": good_class_id,
        "source_split_counts": {
            split: {name: int(counts[split].get(name, 0)) for name in (
                "good_only", "mixed_good_and_defect", "defect_only", "no_annotations"
            )}
            for split in SPLITS
        },
        "output_counts": expected,
        "total_copied_images": int(sum(selected_counts.values())),
        "rules": {
            "training": "Only Good-Welding-only images from the original train split are copied to train/good.",
            "validation": "Good-Welding-only images become val/good; mixed and defect-only images become val/defect.",
            "test": "Good-Welding-only images become test/good; mixed and defect-only images become test/defect.",
            "unused_training_images": "Defect-containing training images are intentionally not copied because this is a one-class normal-only training setup.",
            "bounding_boxes": "YOLO bounding-box labels are preserved in the source dataset but are not copied; this experiment evaluates image-level anomaly detection.",
        },
        "caveats": [
            "good_only is based on labels and is not proof of visually defect-free content.",
            "mixed_good_and_defect images are assigned the anomalous image label because at least one non-Good class is present.",
            "The source dataset and YOLO labels are not modified.",
        ],
    }
    return report, manifest_rows


def main() -> int:
    args = parse_args()
    dataset_root = args.dataset_root.expanduser().resolve()
    if not dataset_root.is_dir():
        raise FileNotFoundError(f"Dataset root not found: {dataset_root}")
    if args.good_class_id not in CLASS_NAMES:
        raise ValueError(f"Unknown Good Welding class ID: {args.good_class_id}")

    output_dir = (
        args.output_dir.expanduser().resolve()
        if args.output_dir
        else dataset_root.parent / "Weld quality inspection.anomaly"
    )
    if (
        output_dir == dataset_root
        or dataset_root in output_dir.parents
        or output_dir in dataset_root.parents
    ):
        raise ValueError("Output directory must be separate from the source dataset (not inside or above it).")
    if output_dir.exists():
        if not args.overwrite:
            raise FileExistsError(
                f"Output directory already exists: {output_dir}\n"
                "Choose another --output-dir or use --overwrite to replace it."
            )
        shutil.rmtree(output_dir)

    output_dir.mkdir(parents=True, exist_ok=True)
    report, manifest_rows = inspect_and_copy(dataset_root, output_dir, args.good_class_id)

    manifest_path = output_dir / "manifest.csv"
    fieldnames = [
        "output_split", "output_class", "expected_label", "source_split",
        "source_category", "image_relative_path", "source_image", "source_label",
        "class_ids", "class_names",
    ]
    with manifest_path.open("w", newline="", encoding="utf-8-sig") as file:
        writer = csv.DictWriter(file, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(manifest_rows)

    report_path = output_dir / "dataset_summary.json"
    report_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    readme = """WELDING ANOMALY DATASET

This is a separate image-level normal/anomalous dataset prepared from the YOLO detection dataset.

Folder layout:
  train/good   - only Good-Welding-only images from the original train split
  valid/good   - Good-Welding-only images from the original validation split
  valid/defect - mixed or defect-only images from the original validation split
  test/good    - Good-Welding-only images from the original test split
  test/defect  - mixed or defect-only images from the original test split

The YOLO bounding-box labels remain in the source dataset and are not needed for this image-level anomaly-detection experiment.
See manifest.csv and dataset_summary.json for provenance and exact counts.
The Good-Welding-only selection is annotation-based and requires visual quality review.
The original source dataset was not modified.
"""
    (output_dir / "README.txt").write_text(readme, encoding="utf-8")

    print("\nANOMALY DATASET PREPARATION COMPLETE")
    print(f"Source: {dataset_root}")
    print(f"Output: {output_dir}")
    print("\nCreated image counts:")
    for key in ("train/good", "valid/good", "valid/defect", "test/good", "test/defect"):
        print(f"  {key}: {report['output_counts'].get(key, 0)}")
    print(f"\nTotal copied images: {report['total_copied_images']}")
    print(f"Manifest: {manifest_path}")
    print(f"Summary:  {report_path}")
    print("\nOriginal dataset and YOLO label files were not modified.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
