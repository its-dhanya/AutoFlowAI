"""Metadata containing all imported source-data models for Alembic."""
from .base import Base
from . import models as _models


target_metadata = Base.metadata
