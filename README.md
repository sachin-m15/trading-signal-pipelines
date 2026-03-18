# Minimal MLOps-Style Batch Job

This repo provides a deterministic, observable batch job that mirrors the MetaStackerBandit signal-pipeline style. It loads config from YAML, reads OHLCV data, computes rolling-mean-based signals, emits structured metrics JSON, and logs detailed steps. It is ready for local runs and Dockerized execution.

## Requirements
- Python 3.9+

## Install dependencies
```bash
pip install -r requirements.txt
```

## Local run
```bash
python run.py --input data.csv --config config.yaml --output metrics.json --log-file run.log
```

## Expected outputs
- `metrics.json`: machine-readable metrics (written on both success and error)
- `run.log`: detailed logs

Example metrics output (from a successful local run):
```json
{
  "version": "v1",
  "rows_processed": 10000,
  "metric": "signal_rate",
  "value": 0.4989,
  "latency_ms": 56,
  "seed": 42,
  "status": "success"
}
```

## Docker
Build and run:
```bash
docker build -t mlops-task .
docker run --rm mlops-task
```

Container behavior:
- Uses `config.yaml` and `data.csv` baked into the image
- Produces `metrics.json` and `run.log` in the container working directory `/app`
- Prints the final metrics JSON to stdout
- Exits with code 0 on success, non-zero on failure

## Notes on processing logic
- Config validation requires keys: `seed` (int), `window` (positive int), `version` (string)
- Dataset validation requires `close` column and non-empty CSV
- Rolling mean uses `window` with `min_periods=window`; signals for rows with insufficient history are set to 0
- Metrics recorded: `rows_processed`, `signal_rate` (mean of signal), `latency_ms`, `seed`, `version`, `status`

## Reproducibility
- Random seed set from config via `numpy.random.seed(seed)`
- No hard-coded paths; all I/O is via CLI arguments
