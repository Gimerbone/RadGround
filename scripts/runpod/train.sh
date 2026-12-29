#!/bin/bash
# Both folds one after the other, then the questions about single findings. Can be run again:
# every fold goes on where it stopped.
set -e
run() { uv run --no-sync python -m "$@"; }
for fold in 0 1; do
  run cxr.detector.train --fold $fold --max-hours "$MAX_HOURS_PER_FOLD" "$@"
  run cxr.detector.asked fold$fold
done
