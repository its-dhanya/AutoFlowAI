import os

# The scenario tests are written against the hand-built 10-order demo day. Tests that need the synthetic dataset
# or the database select it explicitly (O.reset(source=...)).
os.environ.setdefault("AUTOFLOW_DATA", "demo")
# Existing tests stay isolated even when a developer's local .env points at a real database.
# Persistence-focused tests explicitly re-enable the feature against their own SQLite engine.
os.environ.setdefault("AUTOFLOW_RECOVERY_PERSISTENCE", "0")
