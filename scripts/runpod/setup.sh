#!/bin/bash
# On the pod: check the upload, unpack it, install exactly the versions of uv.lock.
# Pictures go on the pod's own fast disk, results on the network volume.
set -euo pipefail
cd /workspace/upload
sha256sum -c SHA256SUMS
mkdir -p /root/cxr/data /workspace/detector
tar -xf code.tar -C /root/cxr
tar -xf data.tar -C /root/cxr/data
ln -sfn /workspace/detector /root/cxr/data/detector
cd /root/cxr
command -v uv >/dev/null || pip install -q --break-system-packages uv
uv sync --frozen --no-dev --group train
echo "pictures: $(ls data/png | wc -l)"
uv run --no-sync python -c "
import pandas, torch
from cxr.detector.model import build
print('torch', torch.__version__, '|', torch.cuda.get_device_name(0), '|', round(torch.cuda.mem_get_info()[1] / 2**30, 1), 'GB')
print('model:', round(sum(p.numel() for p in build().parameters()) / 1e6), 'million numbers')"
echo READY
