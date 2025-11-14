"""Debug script for testing parse_timeseries_from_sql function."""

import argparse
from pathlib import Path

from simulator.parsing import parse_timeseries_from_sql


def main(sql_path: Path, run_period_name: str | None = None) -> None:
    """Run the timeseries parser and print results.

    Args:
        sql_path: Path to the eplusout.sql file
        run_period_name: Optional RunPeriod name to filter by (defaults to first available)
    """
    print("Testing parse_timeseries_from_sql with:")
    print(f"  SQL Path: {sql_path}")
    print(f"  Absolute: {sql_path.absolute()}")
    print(f"  Exists: {sql_path.exists()}")
    print(f"  Run Period: {run_period_name or 'first available'}")
    print()

    if not sql_path.exists():
        print(f"ERROR: SQL file not found at {sql_path}")
        return

    # Parse timeseries data (set breakpoint here to step through)
    result = parse_timeseries_from_sql(sql_path, run_period_name=run_period_name)

    # Print summary
    print("=" * 60)
    print("RESULTS")
    print("=" * 60)
    print(f"Timestamps: {len(result.get('timestamps', []))} entries")
    print(f"Energy consumption: {len(result.get('energy_consumption', []))} entries")
    print(f"Zone temperatures: {len(result.get('zone_temperatures', {}))} zones")
    print(f"Heating loads: {len(result.get('heating_loads', {}))} zones")
    print(f"Cooling loads: {len(result.get('cooling_loads', {}))} zones")
    print()

    # Print sample data
    if result.get("timestamps"):
        print(f"First 3 timestamps: {result['timestamps'][:3]}")
        print(f"Last 3 timestamps: {result['timestamps'][-3:]}")

    if result.get("energy_consumption"):
        print(f"First 3 energy values: {result['energy_consumption'][:3]}")

    if result.get("zone_temperatures"):
        print("\nZone temperatures:")
        for zone, values in result["zone_temperatures"].items():
            print(f"  {zone}: {len(values)} data points")
            if values:
                print(f"    Sample: {values[:3]}")

    if result.get("heating_loads"):
        print("\nHeating loads:")
        for zone, values in result["heating_loads"].items():
            print(f"  {zone}: {len(values)} data points")
            if values:
                print(f"    Sample: {values[:3]}")

    if result.get("cooling_loads"):
        print("\nCooling loads:")
        for zone, values in result["cooling_loads"].items():
            print(f"  {zone}: {len(values)} data points")
            if values:
                print(f"    Sample: {values[:3]}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Debug script for testing parse_timeseries_from_sql function"
    )
    parser.add_argument(
        "--sql-path",
        type=Path,
        default=Path("artifacts/runs/1a6f58e2-324b-4512-8ef9-643adffe3e0b/eplusout.sql"),
        help="Path to the eplusout.sql file (default: artifacts/runs/1a6f58e2.../eplusout.sql)",
    )
    parser.add_argument(
        "--run-period",
        type=str,
        default=None,
        help="RunPeriod name to filter by (default: first available)",
    )

    args = parser.parse_args()
    main(sql_path=args.sql_path, run_period_name=args.run_period)
