import sys
from pathlib import Path

# Make ``forecaster`` and the training pipeline it scores with (``forecasting``)
# importable, as the prediction image lays them out.
REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO_ROOT / "shared"), str(REPO_ROOT / "ml" / "hist-grad-classifier")]
