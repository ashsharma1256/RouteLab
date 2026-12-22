"""Refresh the public methodology snapshot and validate the demo without HTTP."""

import json
from pathlib import Path

from backend import optimization_config as config
from backend.geography import EARTH_M
from backend.models import Results
from backend.units import M_PER_FOOT, M_PER_MILE


def fields(model):
    """Make read-only configuration mappings JSON serializable."""
    return {k: dict(v) if hasattr(v, "items") else v for k, v in vars(model).items()}


def main():
    folder = Path(__file__).parent / "src"
    Results.model_validate_json((folder / "demo.json").read_text())
    # Only retain reviewed, anonymous summaries. Never import private run logs.
    source = target = folder / "parameters.json"
    snapshot = dict(
        units=dict(mile=M_PER_MILE, foot=M_PER_FOOT, earth=EARTH_M),
        model=fields(config.OptimizationConfig()),
        search=fields(config.SearchConfig()),
        strategies=config.VALIDATION_STRATEGIES,
        experimental=config.REFINEMENT_PROFILES["experimental"],
        stop=fields(config.StopConfig()),
        comparisons=json.loads(source.read_text())["comparisons"],
    )
    target.write_text(json.dumps(snapshot, indent=2) + "\n")


if __name__ == "__main__":
    main()
