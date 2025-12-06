"""Seed weather files from climate.onebuilding.org."""

import sys
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent))

import hashlib
import shutil
import tempfile
import zipfile

import httpx
from sqlmodel import Session, select

from app.weather.parser import parse_epw_metadata
from app.weather.storage import store_seeded_weather_file
from core.db import create_session_factory
from core.logging import configure_logging, get_logger
from core.models import WeatherFile

configure_logging()
logger = get_logger(__name__)
SessionLocal = create_session_factory()


# Curated list of ~30 global locations covering all ASHRAE climate zones
WEATHER_LOCATIONS = [
    # US - Major cities across all climate zones
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/FL_Florida/USA_FL_Miami.Intl.AP.722020_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/TX_Texas/USA_TX_Houston-Bush.Intercontinental.AP.722430_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/AZ_Arizona/USA_AZ_Phoenix-Sky.Harbor.Intl.AP.722780_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/CA_California/USA_CA_Los.Angeles.Intl.AP.722950_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/CA_California/USA_CA_San.Francisco.Intl.AP.724940_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/IL_Illinois/USA_IL_Chicago.OHare.Intl.AP.725300_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/NY_New_York/USA_NY_New.York-Kennedy.Intl.AP.744860_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/MA_Massachusetts/USA_MA_Boston-Logan.Intl.AP.725090_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/WA_Washington/USA_WA_Seattle-Tacoma.Intl.AP.727930_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/CO_Colorado/USA_CO_Denver.Intl.AP.725650_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/MN_Minnesota/USA_MN_Minneapolis-St.Paul.Intl.AP.726580_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/AK_Alaska/USA_AK_Anchorage-Merrill.Field.702735_TMY3.zip",
        "priority": 1,
    },
    # Canada
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/CAN_Canada/ON_Ontario/CAN_ON_Toronto.Pearson.Intl.AP.716240_CWEC.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/CAN_Canada/QC_Quebec/CAN_QC_Montreal-Trudeau.Intl.AP.716270_CWEC.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/CAN_Canada/BC_British_Columbia/CAN_BC_Vancouver.Intl.AP.718920_CWEC.zip",
        "priority": 2,
    },
    # Europe
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/GBR_United_Kingdom/ENG_England/GBR_ENG_London-Heathrow.Intl.AP.037720_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/FRA_France/IF_Ile-de-France/FRA_IF_Paris-Orly.AP.071490_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/DEU_Germany/BE_Berlin/DEU_BE_Berlin-Tegel.AP.103820_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/ESP_Spain/MD_Madrid/ESP_MD_Madrid-Barajas-Suarez.AP.082210_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/ITA_Italy/LZ_Lazio/ITA_LZ_Roma-Ciampino.AP.162390_TMYx.2004-2018.zip",
        "priority": 2,
    },
    # Asia
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/CHN_China/BJ_Beijing/CHN_BJ_Beijing-Capital.Intl.AP.545110_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/JPN_Japan/TK_Tokyo/JPN_TK_Tokyo.Intl.AP-Haneda.AP.476710_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/IND_India/DL_Delhi/IND_DL_New.Delhi-Safdarjung.AP.421820_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_5_Southwest_Pacific/SGP_Singapore/SGP_SG_Singapore-Changi.Intl.AP.486980_TMYx.2004-2018.zip",
        "priority": 2,
    },
    # Australia
    {
        "url": "https://climate.onebuilding.org/WMO_Region_5_Southwest_Pacific/AUS_Australia/NSW_New_South_Wales/AUS_NSW_Sydney.Intl.AP.947670_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_5_Southwest_Pacific/AUS_Australia/VIC_Victoria/AUS_VIC_Melbourne.Intl.AP.948660_TMYx.2004-2018.zip",
        "priority": 2,
    },
    # South America
    {
        "url": "https://climate.onebuilding.org/WMO_Region_3_South_America/BRA_Brazil/SP_Sao_Paulo/BRA_SP_Sao.Paulo-Congonhas.AP.837800_TMYx.2004-2018.zip",
        "priority": 3,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_3_South_America/ARG_Argentina/BA_Buenos_Aires/ARG_BA_Ezeiza-Pistarini.Intl.AP.875760_TMYx.2004-2018.zip",
        "priority": 3,
    },
    # Middle East
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/ARE_United_Arab_Emirates/ARE_DU_Dubai.Intl.AP.411940_TMYx.2004-2018.zip",
        "priority": 3,
    },
    # Africa
    {
        "url": "https://climate.onebuilding.org/WMO_Region_1_Africa/ZAF_South_Africa/WC_Western_Cape/ZAF_WC_Cape.Town.Intl.AP.688160_TMYx.2004-2018.zip",
        "priority": 3,
    },
]


class WeatherDownloadResult:
    """Result of downloading weather files from ZIP archive."""

    def __init__(self, epw_path: Path, ddy_path: Path | None, tmp_dir: Path):
        self.epw_path = epw_path
        self.ddy_path = ddy_path
        self.tmp_dir = tmp_dir

    def cleanup(self) -> None:
        """Remove temporary directory and all extracted files."""
        shutil.rmtree(self.tmp_dir, ignore_errors=True)


def download_weather_files(url: str, timeout: int = 60) -> WeatherDownloadResult | None:
    """
    Download and extract EPW and DDY files from zip archive.

    Args:
        url: URL to zip file containing EPW and other formats
        timeout: Download timeout in seconds

    Returns:
        WeatherDownloadResult with paths to extracted files, or None if failed
    """
    try:
        logger.info("downloading_weather_zip", url=url)

        with httpx.Client(timeout=timeout, follow_redirects=True) as client:
            response = client.get(url)
            response.raise_for_status()

            # Save zip to temporary file
            with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_zip:
                tmp_zip.write(response.content)
                tmp_zip_path = Path(tmp_zip.name)

            logger.info("zip_downloaded", url=url, size_bytes=tmp_zip_path.stat().st_size)

            # Extract EPW and DDY files from zip
            with zipfile.ZipFile(tmp_zip_path, "r") as zip_ref:
                # Find the .epw file in the archive
                epw_files = [name for name in zip_ref.namelist() if name.lower().endswith(".epw")]
                ddy_files = [name for name in zip_ref.namelist() if name.lower().endswith(".ddy")]

                if not epw_files:
                    logger.error("no_epw_in_zip", url=url, files=zip_ref.namelist())
                    tmp_zip_path.unlink()
                    return None

                # Extract to temporary directory
                tmp_dir = Path(tempfile.mkdtemp())

                # Extract EPW file
                epw_filename = epw_files[0]
                logger.info("extracting_epw", filename=epw_filename)
                zip_ref.extract(epw_filename, tmp_dir)
                epw_path = tmp_dir / epw_filename

                # Extract DDY file if available
                ddy_path: Path | None = None
                if ddy_files:
                    ddy_filename = ddy_files[0]
                    logger.info("extracting_ddy", filename=ddy_filename)
                    zip_ref.extract(ddy_filename, tmp_dir)
                    ddy_path = tmp_dir / ddy_filename
                else:
                    logger.warning("no_ddy_in_zip", url=url)

            # Clean up zip file
            tmp_zip_path.unlink()

            logger.info(
                "weather_files_extracted",
                epw_path=str(epw_path),
                ddy_path=str(ddy_path) if ddy_path else None,
            )
            return WeatherDownloadResult(epw_path=epw_path, ddy_path=ddy_path, tmp_dir=tmp_dir)

    except zipfile.BadZipFile as e:
        logger.error("invalid_zip", url=url, error=str(e))
        return None
    except Exception as e:
        logger.error("weather_download_failed", url=url, error=str(e))
        return None


def seed_weather_file(session: Session, url: str) -> WeatherFile | None:
    """
    Download and seed a weather file (EPW and DDY).

    Args:
        session: Database session
        url: URL to weather ZIP file

    Returns:
        Created WeatherFile record, or None if failed
    """
    try:
        # Download files
        download_result = download_weather_files(url)
        if not download_result:
            return None

        # Parse metadata
        metadata = parse_epw_metadata(download_result.epw_path)

        # Compute SHA256
        sha256 = hashlib.sha256(download_result.epw_path.read_bytes()).hexdigest()

        # Check if already exists
        existing = session.exec(select(WeatherFile).where(WeatherFile.sha256 == sha256)).first()
        if existing:
            logger.info("weather_file_exists", location=existing.location_name)

            # Check if DDY file is missing on disk and copy if available
            if download_result.ddy_path:
                from core.config import get_settings

                settings = get_settings()
                epw_path = settings.artifacts_base_path / existing.file_path
                ddy_target = epw_path.with_suffix(".ddy")

                if not ddy_target.exists():
                    shutil.copy2(download_result.ddy_path, ddy_target)
                    logger.info(
                        "ddy_file_added_to_existing",
                        weather_id=str(existing.id),
                        ddy_path=str(ddy_target),
                    )

            download_result.cleanup()
            return existing

        # Store files (EPW and optionally DDY) with TMY type in filename
        stored_path, relative_path = store_seeded_weather_file(
            epw_path=download_result.epw_path,
            ddy_path=download_result.ddy_path,
            country=metadata["country"],
            city=metadata["city"],
            wmo_station=metadata.get("wmo_station"),
            tmy_type=metadata.get("tmy_type"),
            tmy_years=metadata.get("tmy_years"),
        )

        # Create database record
        weather = WeatherFile(
            location_name=metadata["location_name"],
            city=metadata["city"],
            state=metadata.get("state"),
            country=metadata["country"],
            climate_zone=metadata["climate_zone"],
            latitude_deg=metadata["latitude_deg"],
            longitude_deg=metadata["longitude_deg"],
            elevation_m=metadata.get("elevation_m"),
            wmo_station=metadata.get("wmo_station"),
            tmy_type=metadata.get("tmy_type"),
            tmy_years=metadata.get("tmy_years"),
            source="seeded",
            file_path=relative_path.as_posix(),
            sha256=sha256,
            file_size_bytes=stored_path.stat().st_size,
            epw_metadata=metadata,
        )

        session.add(weather)
        session.commit()
        session.refresh(weather)

        # Clean up temp directory
        download_result.cleanup()

        logger.info(
            "weather_file_seeded", weather_id=str(weather.id), location=weather.location_name
        )

        return weather

    except Exception as e:
        logger.error("weather_seed_failed", url=url, error=str(e), exc_info=True)
        return None


def main() -> None:
    """Main seeding function."""
    logger.info("starting_weather_seed", total_locations=len(WEATHER_LOCATIONS))

    with SessionLocal() as session:
        success_count = 0
        fail_count = 0

        for location in WEATHER_LOCATIONS:
            url: str = location["url"]  # type: ignore[assignment]
            result = seed_weather_file(session, url)

            if result:
                success_count += 1
            else:
                fail_count += 1

        logger.info(
            "weather_seed_completed",
            success=success_count,
            failed=fail_count,
            total=len(WEATHER_LOCATIONS),
        )

        print("\n✅ Seeding completed!")
        print(f"   Success: {success_count}")
        print(f"   Failed:  {fail_count}")
        print(f"   Total:   {len(WEATHER_LOCATIONS)}")


if __name__ == "__main__":
    main()
