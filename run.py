import argparse
import csv
import json
import logging
import random
import sys
import time
from collections import deque
from pathlib import Path

import yaml


REQUIRED_CONFIG_KEYS = {"seed", "window", "version"}


def setup_logging(log_file: Path) -> logging.Logger:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_format = "%(asctime)s | %(levelname)s | %(message)s"
    logging.basicConfig(
        level=logging.INFO,
        format=log_format,
        handlers=[
            logging.FileHandler(log_file, mode="w"),
            logging.StreamHandler(sys.stdout),
        ],
    )
    return logging.getLogger("mlops_task")


def load_config(config_path: Path) -> dict:
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with config_path.open("r", encoding="utf-8") as f:
        try:
            cfg = yaml.safe_load(f)
        except yaml.YAMLError as exc:
            raise ValueError(f"Invalid YAML in config: {exc}")

    if not isinstance(cfg, dict):
        raise ValueError("Config must be a mapping of keys to values")

    missing = REQUIRED_CONFIG_KEYS - set(cfg.keys())
    if missing:
        raise ValueError(f"Config missing required keys: {', '.join(sorted(missing))}")

    seed = cfg.get("seed")
    window = cfg.get("window")
    version = cfg.get("version")

    if not isinstance(seed, int):
        raise ValueError("Config 'seed' must be an integer")
    if not isinstance(window, int) or window <= 0:
        raise ValueError("Config 'window' must be a positive integer")
    if not isinstance(version, str) or not version.strip():
        raise ValueError("Config 'version' must be a non-empty string")

    return {"seed": seed, "window": window, "version": version}


def set_seed(seed: int) -> None:
    random.seed(seed)


def stream_signals(input_path: Path, window: int, logger: logging.Logger):
    if not input_path.exists():
        raise FileNotFoundError(f"Input data file not found: {input_path}")

    try:
        f = input_path.open("r", encoding="utf-8")
    except Exception as exc:
        raise ValueError(f"Failed to open CSV: {exc}")

    with f:
        reader = csv.DictReader(f)
        if reader.fieldnames is None:
            raise ValueError("Invalid CSV: missing header")
        if "close" not in reader.fieldnames:
            raise ValueError("Required column 'close' missing from input data")

        window_values: deque[float] = deque(maxlen=window)
        window_sum = 0.0
        rows_processed = 0
        signal_sum = 0

        for row in reader:
            rows_processed += 1
            close_raw = row.get("close")
            try:
                close_val = float(close_raw)
            except (TypeError, ValueError):
                raise ValueError(f"Row {rows_processed}: invalid close value '{close_raw}'")

            if len(window_values) == window:
                window_sum -= window_values[0]
            window_values.append(close_val)
            window_sum += close_val

            if len(window_values) == window:
                rolling_mean = window_sum / window
                signal = 1 if close_val > rolling_mean else 0
            else:
                signal = 0

            signal_sum += signal

        if rows_processed == 0:
            raise ValueError("Input data is empty")

        signal_rate = signal_sum / rows_processed

    logger.info("Rows processed: %s", rows_processed)
    return rows_processed, signal_rate


def write_metrics(metrics_path: Path, payload: dict) -> None:
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    with metrics_path.open("w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)


def safe_version(config_path: Path) -> str:
    try:
        with config_path.open("r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        if isinstance(cfg, dict) and "version" in cfg:
            return str(cfg["version"])
    except Exception:
        return "unknown"
    return "unknown"


def main():
    parser = argparse.ArgumentParser(description="Compute rolling mean signals and metrics.")
    parser.add_argument("--input", required=True, help="Path to input data CSV")
    parser.add_argument("--config", required=True, help="Path to YAML config")
    parser.add_argument("--output", required=True, help="Path to metrics JSON output")
    parser.add_argument("--log-file", required=True, help="Path to log file")
    args = parser.parse_args()

    metrics_path = Path(args.output)
    log_path = Path(args.log_file)
    logger = setup_logging(log_path)

    start_time = time.perf_counter()

    logger.info("Job started")
    try:
        cfg = load_config(Path(args.config))
        set_seed(cfg["seed"])
        logger.info(
            "Config loaded: seed=%s window=%s version=%s",
            cfg["seed"],
            cfg["window"],
            cfg["version"],
        )

        rows_processed, signal_rate = stream_signals(Path(args.input), cfg["window"], logger)
        logger.info("Rolling mean and signals computed with window=%s", cfg["window"])
        latency_ms = int((time.perf_counter() - start_time) * 1000)

        metrics_payload = {
            "version": cfg["version"],
            "rows_processed": rows_processed,
            "metric": "signal_rate",
            "value": round(signal_rate, 4),
            "latency_ms": latency_ms,
            "seed": cfg["seed"],
            "status": "success",
        }

        write_metrics(metrics_path, metrics_payload)
        logger.info(
            "Metrics written: rows_processed=%s signal_rate=%.4f latency_ms=%s status=%s",
            rows_processed,
            metrics_payload["value"],
            latency_ms,
            metrics_payload["status"],
        )

        print(json.dumps(metrics_payload))
        logger.info("Job completed successfully")
        return 0

    except Exception as exc:  # noqa: BLE001
        latency_ms = int((time.perf_counter() - start_time) * 1000)
        version = safe_version(Path(args.config))
        error_payload = {
            "version": version,
            "status": "error",
            "error_message": str(exc),
        }
        write_metrics(metrics_path, error_payload)
        logger.exception("Job failed after %sms", latency_ms)
        print(json.dumps(error_payload))
        sys.exit(1)


if __name__ == "__main__":
    main()
