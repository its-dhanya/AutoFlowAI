"""Validated, transactional CSV ingestion for generated source datasets."""

from .loader import ingest_prepared, prepare_ingestion

__all__ = ["ingest_prepared", "prepare_ingestion"]
