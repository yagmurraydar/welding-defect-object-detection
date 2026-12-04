
from pathlib import Path
import argparse

from ultralytics import YOLO


def main():
    parser = argparse.ArgumentParser(
        description="Train the YOLO26n welding defect detection baseline."
    )

    parser.add_argument(
        "--dataset-root",
        type=Path,
        required=True,
        help="Path to the detection dataset.",
    )

    parser.add_argument(
        "--weights",
        type=Path,
        required=True,
        help="Path to pretrained YOLO weights.",
    )

    parser.add_argument(
        "--project",
        type=Path,
        required=True,
        help="Directory for training outputs.",
    )

    parser.add_argument(
        "--name",
        type=str,
        default="baseline_640_10ep",
        help="Experiment name.",
    )

    parser.add_argument(
        "--epochs",
        type=int,
        default=10,
        help="Number of training epochs.",
    )

    args = parser.parse_args()

    dataset_root = args.dataset_root.resolve()
    weights = args.weights.resolve()
    project = args.project.resolve()

    data_yaml = dataset_root / "data.yaml"
    run_directory = project / args.name

    if not dataset_root.is_dir():
        raise FileNotFoundError(dataset_root)

    if not data_yaml.is_file():
        raise FileNotFoundError(data_yaml)

    if not weights.is_file():
        raise FileNotFoundError(weights)

    if args.epochs < 1:
        raise ValueError("Epoch count must be at least 1.")

    if run_directory.exists():
        raise FileExistsError(
            f"Experiment already exists: {run_directory}. "
            "Choose a different name."
        )

    print("Loading YOLO26n...")
    model = YOLO(str(weights))

    print("\nStarting baseline training...")
    print(f"Epochs: {args.epochs}")
    print("Image size: 640")
    print("Batch: 1")
    print("Device: CPU")

    model.train(
        data=str(data_yaml),
        epochs=args.epochs,
        imgsz=640,
        batch=1,
        workers=0,
        device="cpu",
        cache=False,
        amp=False,
        fraction=1.0,
        val=True,
        plots=True,
        seed=42,
        deterministic=True,
        patience=10,
        project=str(project),
        name=args.name,
        exist_ok=False,
    )

    print("\nBASELINE TRAINING COMPLETED!")
    print(f"Results: {run_directory}")


if __name__ == "__main__":
    main()
