from pathlib import Path

# Path to SQLite DB file. Default: `__storage__/memory.db` next to the package root.
DB_PATH: str = str(Path(__file__).resolve().parents[1] / "__storage__" / "memory.db")

# Other memory config options may be added here later (decay rates, capacities, ...)
