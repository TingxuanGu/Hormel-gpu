"""Optional test for the v2 image. Only synthetic data, no patient data."""

import json
import os
from pathlib import Path
import sys
import torch

sys.path.insert(0, "/opt/txgu-v2/scripts")
from bridge import run

out = Path(os.environ["HORMEL_OUTPUT"])
values = json.loads((Path(os.environ["HORMEL_INPUT"]) / "numbers.json").read_text())
assert torch.cuda.is_available() and torch.cuda.device_count() == 1
result = torch.tensor(values, dtype=torch.float32, device="cuda").square().sum().item()
assert result == sum(i * i for i in values)
for sub in ("raw_data", "scripts", "logs", "results"):
    (out / sub).mkdir()
saved, models, checks = run(out, "cuda")
assert checks.count("RDS OK") == 2 and len(models) == 2
assert (saved / "with_embeddings.rds").stat().st_size and (
    saved / "demo.h5ad"
).stat().st_size
report = dict(
    gpu=torch.cuda.get_device_name(),
    torch=torch.__version__,
    cuda=torch.version.cuda,
    squares=result,
    models=models,
    checks=checks,
    demo=saved.name,
)
(out / "summary.json").write_text(json.dumps(report, indent=2))
print(json.dumps(report))
