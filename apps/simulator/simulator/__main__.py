"""CLI entry point for simulator."""

import json
from pathlib import Path

import click

from core.logging import configure_logging, get_logger
from simulator.runners import run_simulation

configure_logging()
logger = get_logger(__name__)


@click.group()
def cli() -> None:
    """EnergyPlus simulation CLI."""
    pass


@cli.command()
@click.option("--params", type=click.Path(exists=True), required=True, help="Parameters JSON file")
@click.option("--out", type=click.Path(), required=True, help="Output directory")
def run(params: str, out: str) -> None:
    """Run EnergyPlus simulation with given parameters."""
    # Load parameters
    params_path = Path(params)
    with params_path.open() as f:
        params_data = json.load(f)

    logger.info("starting_simulation", params_file=params, output_dir=out)

    # Run simulation
    result = run_simulation(params_data, out)

    logger.info(
        "simulation_completed",
        status=result.get("status"),
        metrics=result.get("metrics"),
    )

    # Write result summary
    output_dir = Path(out)
    output_dir.mkdir(parents=True, exist_ok=True)
    result_path = output_dir / "result.json"
    with result_path.open("w") as f:
        json.dump(result, f, indent=2)

    click.echo(f"Simulation completed. Results written to {result_path}")


if __name__ == "__main__":
    cli()
