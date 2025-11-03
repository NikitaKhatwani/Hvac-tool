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
from weather.parser import parse_epw_metadata
from weather.storage import store_seeded_weather_file

from core.db import create_session_factory
from core.logging import configure_logging, get_logger
from core.models import WeatherFile

configure_logging()
logger = get_logger(__name__)
SessionLocal = create_session_factory()


# Curated list of ~50 global locations covering all ASHRAE climate zones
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
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/IL_Illinois/USA_IL_Chicago-OHare.Intl.AP.725300_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/NY_New_York/USA_NY_New.York-J.F.Kennedy.Intl.AP.744860_TMY3.zip",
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
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/CO_Colorado/USA_CO_Denver-Stapleton.Intl.AP.724690_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/MN_Minnesota/USA_MN_Minneapolis-St.Paul.Intl.AP.726580_TMY3.zip",
        "priority": 1,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/USA_United_States_of_America/AK_Alaska/USA_AK_Anchorage-Ted.Stevens.Intl.AP.702730_TMY3.zip",
        "priority": 1,
    },
    # Canada
    {
        "url": "https://climate.onebuilding.org/WMO_Region_4_North_and_Central_America/CAN_Canada/ON_Ontario/CAN_ON_Toronto.716240_CWEC.zip",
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
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/GBR_United_Kingdom/ENG_England/GBR_ENG_London.City.AP.037760_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/FRA_France/IDF_Ile-de-France/FRA_IDF_Paris-Orly.AP.071490_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/DEU_Germany/BE_Berlin/DEU_BE_Berlin-Tegel.AP.103840_TMYx.2004-2018.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/ESP_Spain/Madrid/ESP_Madrid.082210_SWEC.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_6_Europe/ITA_Italy/RM_Roma/ITA_RM_Rome-Ciampino.AP.162390_IGDG.zip",
        "priority": 2,
    },
    # Asia
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/CHN_China/BJ_Beijing/CHN_BJ_Beijing.Capital.Intl.AP.545110_CSWD.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/JPN_Japan/13_Tokyo/JPN_13_Tokyo.476200_IWEC.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/IND_India/DL_Delhi/IND_DL_New.Delhi-Safdarjung.AP.421820_ISHRAE.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/SGP_Singapore/SGP_Singapore.486980_IWEC.zip",
        "priority": 2,
    },
    # Australia
    {
        "url": "https://climate.onebuilding.org/WMO_Region_5_Southwest_Pacific/AUS_Australia/NSW_New_South_Wales/AUS_NSW_Sydney.947670_IWEC.zip",
        "priority": 2,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_5_Southwest_Pacific/AUS_Australia/VIC_Victoria/AUS_VIC_Melbourne.948660_IWEC.zip",
        "priority": 2,
    },
    # South America
    {
        "url": "https://climate.onebuilding.org/WMO_Region_3_South_America/BRA_Brazil/SP_Sao_Paulo/BRA_SP_Sao.Paulo.837800_INMET.zip",
        "priority": 3,
    },
    {
        "url": "https://climate.onebuilding.org/WMO_Region_3_South_America/ARG_Argentina/BA_Buenos_Aires/ARG_BA_Buenos.Aires-Ezeiza.AP.875760_IWEC.zip",
        "priority": 3,
    },
    # Middle East
    {
        "url": "https://climate.onebuilding.org/WMO_Region_2_Asia/ARE_United_Arab_Emirates/DXB_Dubai/ARE_DXB_Dubai.Intl.AP.411940_TMYx.2004-2018.zip",
        "priority": 3,
    },
    # Africa
    {
        "url": "https://climate.onebuilding.org/WMO_Region_1_Africa/ZAF_South_Africa/WC_Western_Cape/ZAF_WC_Cape.Town.Intl.AP.688160_IWEC.zip",
        "priority": 3,
    },
]


def download_epw(url: str, timeout: int = 60) -> Path | None:
    """
    Download and extract EPW file from zip archive.

    Args:
        url: URL to zip file containing EPW and other formats
        timeout: Download timeout in seconds

    Returns:
        Path to extracted EPW file, or None if failed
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

            # Extract EPW file from zip
            with zipfile.ZipFile(tmp_zip_path, "r") as zip_ref:
                # Find the .epw file in the archive
                epw_files = [name for name in zip_ref.namelist() if name.lower().endswith(".epw")]

                if not epw_files:
                    logger.error("no_epw_in_zip", url=url, files=zip_ref.namelist())
                    tmp_zip_path.unlink()
                    return None

                # Extract the first EPW file found
                epw_filename = epw_files[0]
                logger.info("extracting_epw", filename=epw_filename)

                # Extract to temporary directory
                tmp_dir = Path(tempfile.mkdtemp())
                zip_ref.extract(epw_filename, tmp_dir)
                epw_path = tmp_dir / epw_filename

            # Clean up zip file
            tmp_zip_path.unlink()

            logger.info("epw_extracted", path=str(epw_path), size_bytes=epw_path.stat().st_size)
            return epw_path

    except zipfile.BadZipFile as e:
        logger.error("invalid_zip", url=url, error=str(e))
        return None
    except Exception as e:
        logger.error("epw_download_failed", url=url, error=str(e))
        return None


def seed_weather_file(session: Session, url: str) -> WeatherFile | None:
    """
    Download and seed a weather file.

    Args:
        session: Database session
        url: URL to EPW file

    Returns:
        Created WeatherFile record, or None if failed
    """
    try:
        # Download file
        tmp_path = download_epw(url)
        if not tmp_path:
            return None

        # Parse metadata
        metadata = parse_epw_metadata(tmp_path)

        # Compute SHA256
        sha256 = hashlib.sha256(tmp_path.read_bytes()).hexdigest()

        # Check if already exists
        existing = session.exec(select(WeatherFile).where(WeatherFile.sha256 == sha256)).first()
        if existing:
            logger.info("weather_file_exists", location=existing.location_name)
            # Clean up temp directory
            shutil.rmtree(tmp_path.parent, ignore_errors=True)
            return existing

        # Store file
        stored_path, relative_path = store_seeded_weather_file(
            tmp_path,
            country=metadata["country"],
            city=metadata["city"],
            wmo_station=metadata.get("wmo_station"),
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
        shutil.rmtree(tmp_path.parent, ignore_errors=True)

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
