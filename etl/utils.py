"""Shared helpers for the ETL scripts: logging, downloads and Parquet output."""

from __future__ import annotations

import logging
import time
from pathlib import Path

import pandas as pd
import requests

from etl.config import HTTP_RETRIES, HTTP_TIMEOUT_SECONDS

try:
    # Verify HTTPS certificates with the operating system's trust store, as
    # browsers do. Some public portals (for example, the INE) do not send their
    # full certificate chain; the system store completes it, while Python's
    # default bundle rejects the connection. Verification stays enabled.
    import truststore

    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover - truststore is listed in requirements.txt
    pass

# Some public data portals reject requests without a browser-like user agent.
_HEADERS = {"User-Agent": "Mozilla/5.0 (RackCast data pipeline)"}


def get_logger(name: str) -> logging.Logger:
    """Return a logger with a consistent format for all pipeline steps."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
    )
    return logging.getLogger(name)


def download_file(url: str, destination: Path, force: bool = False) -> Path:
    """Download ``url`` to ``destination`` and return the local path.

    The file is written to a temporary name first and renamed when complete,
    so an interrupted download never leaves a corrupt file in the Data Lake.
    Existing files are reused unless ``force`` is True.

    Raises:
        requests.HTTPError: if the server answers with an error status
            after all retries.
    """
    logger = get_logger("download")
    if destination.exists() and not force:
        logger.info("Using cached file %s", destination)
        return destination

    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(destination.suffix + ".part")

    for attempt in range(1, HTTP_RETRIES + 1):
        try:
            logger.info("Downloading %s (attempt %d/%d)", url, attempt, HTTP_RETRIES)
            response = requests.get(url, headers=_HEADERS, timeout=HTTP_TIMEOUT_SECONDS)
            response.raise_for_status()
            temporary.write_bytes(response.content)
            temporary.replace(destination)
            logger.info("Saved %s (%.1f KB)", destination, len(response.content) / 1024)
            return destination
        except requests.HTTPError:
            # A 4xx/5xx answer will not change on retry for static files.
            raise
        except requests.exceptions.SSLError as error:
            # A certificate problem will not change on retry either.
            raise RuntimeError(
                f"Could not verify the HTTPS certificate of {url}. "
                f"Download the file in a browser and save it as {destination}, "
                "then run the pipeline again: cached files are reused."
            ) from error
        except requests.RequestException as error:
            if attempt == HTTP_RETRIES:
                raise
            wait_seconds = 2**attempt
            logger.warning("Download failed (%s). Retrying in %d s", error, wait_seconds)
            time.sleep(wait_seconds)

    raise RuntimeError("Unreachable: the retry loop always returns or raises.")


def write_parquet(frame: pd.DataFrame, destination: Path) -> Path:
    """Write ``frame`` to the processed zone of the Data Lake as Parquet."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(destination, index=False)
    get_logger("parquet").info("Wrote %d rows to %s", len(frame), destination)
    return destination
