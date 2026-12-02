"""OneStream Builder: client trial balance + mapping Excel -> OneStream XML, no AI tokens."""
from .ingest import load_config, load_workbooks
from .pipeline import RunResult, run

__all__ = ["load_config", "load_workbooks", "run", "RunResult"]
