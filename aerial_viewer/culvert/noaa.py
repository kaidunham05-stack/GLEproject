"""
Download NOAA Atlas 14 rainfall intensity and depth tables for a site.

The Precipitation Frequency Data Server (PFDS) returns the same CSV text as its
web page's download button, so ``rainfall.py`` reads these files unchanged.
"""

from pathlib import Path
import ssl
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from .rainfall import parse_idf_text


PFDS_URL = "https://hdsc.nws.noaa.gov/cgi-bin/new/fe_text_mean.csv"
TIMEOUT_SECONDS = 30
MAX_RESPONSE_BYTES = 200_000
FILES = {"intensity": ("intensity_in_per_hr.csv", "in/hr"), "depth": ("depth_in.csv", "in")}


class RainfallUnavailable(Exception):
    """
    NOAA could not be reached.
    """


def certificate_context():
    """
    Use certifi's certificates when present; python.org builds for macOS ship without any.
    """

    try:

        import certifi

    except ImportError:

        return ssl.create_default_context()

    return ssl.create_default_context(cafile=certifi.where())


def download(latitude, longitude, data):

    query = urlencode({"lat": f"{latitude:.4f}", "lon": f"{longitude:.4f}", "data": data, "units": "english", "series": "pds"})
    request = Request(f"{PFDS_URL}?{query}", headers={"User-Agent": "culvert-sizing-tool"})

    try:

        with urlopen(request, timeout=TIMEOUT_SECONDS, context=certificate_context()) as response:

            return response.read(MAX_RESPONSE_BYTES).decode("utf-8", "replace")

    except (URLError, OSError) as error:

        raise RainfallUnavailable("NOAA's rainfall server could not be reached. Check the internet connection and try again, or use the rainfall files already in the project.") from error


def fetch_rainfall(folder, latitude, longitude, fetch=download):
    """
    Save both tables to ``folder/data/rainfall`` after checking that each one is complete.
    """

    texts = {}

    for data, (name, units) in FILES.items():

        text = fetch(latitude, longitude, data)

        try:

            table = parse_idf_text(text, name)

        except ValueError as error:

            raise ValueError(f"NOAA Atlas 14 has no rainfall data for {latitude:.4f}, {longitude:.4f}.") from error

        if table.units != units: raise ValueError(f"NOAA returned {table.units} where {units} was expected for {name}.")

        texts[name] = text

    directory = Path(folder) / "data" / "rainfall"
    directory.mkdir(parents=True, exist_ok=True)

    for name, text in texts.items():

        temporary = directory / f"{name}.tmp"
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(directory / name)

    return list(texts)
