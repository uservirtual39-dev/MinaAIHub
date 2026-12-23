"""Public synthetic example; no credentials, no internet and no trading data."""
import json
from pathlib import Path
from statistics import mean
values = [2, 4, 6, 8, 10]
Path("/kaggle/working/result.json").write_text(json.dumps({"count": len(values), "mean": mean(values)}))
