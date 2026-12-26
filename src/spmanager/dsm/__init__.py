"""DSM integration: official HTTP API client and Synology Photos source (ADR-0007)."""

from .client import DsmApiError, DsmClient, DsmCredentials, Transport
from .photos import SynologyPhotosSource, normalize_folder_path, parse_filestation_response

__all__ = [
    "DsmApiError",
    "DsmClient",
    "DsmCredentials",
    "Transport",
    "SynologyPhotosSource",
    "normalize_folder_path",
    "parse_filestation_response",
]
