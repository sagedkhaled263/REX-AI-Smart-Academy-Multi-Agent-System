"""Agent 1 settings (the model and the vector store have their own settings in online_pipeline/llm.py and offline_indexing/store.py)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKPOINT_DB = ROOT / "data" / "runtime" / "agent1_checkpoints.sqlite"   # per-conversation memory, gitignored
