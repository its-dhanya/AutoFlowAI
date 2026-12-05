import os

# The scenario tests are written against the hand-built 10-order demo day. Tests that need the synthetic dataset
# or the database select it explicitly (O.reset(source=...)).
os.environ.setdefault("AUTOFLOW_DATA", "demo")
