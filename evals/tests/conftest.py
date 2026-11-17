import sys
from pathlib import Path

# Make `import evals` work whether pytest runs from `agent/` or from the repository root.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
