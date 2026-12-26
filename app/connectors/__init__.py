"""GFI DentalOS Connector Gateway package (M2)."""

from app.connectors.base import BaseConnector, ConnectorError, ConnectorManifest, validate_auth_ref
from app.connectors.registry import get_connector, list_connector_manifests

__all__ = [
    "BaseConnector",
    "ConnectorError",
    "ConnectorManifest",
    "get_connector",
    "list_connector_manifests",
    "validate_auth_ref",
]
