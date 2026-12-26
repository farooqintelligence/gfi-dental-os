"""Versioned Connector Gateway capability registry (M2)."""

from __future__ import annotations

from app.connectors.base import BaseConnector, ConnectorManifest
from app.connectors.synthetic_pms import SyntheticPMSConnector


_CONNECTOR_REGISTRY: dict[str, BaseConnector] = {
    SyntheticPMSConnector.PROVIDER: SyntheticPMSConnector(),
}


def list_connector_manifests() -> list[ConnectorManifest]:
    return [connector.manifest() for connector in _CONNECTOR_REGISTRY.values()]


def get_connector(provider: str) -> BaseConnector:
    key = provider.strip().lower()
    connector = _CONNECTOR_REGISTRY.get(key)
    if connector is None:
        supported = ", ".join(sorted(_CONNECTOR_REGISTRY.keys()))
        raise KeyError(f"Unsupported connector provider '{provider}'. Supported: {supported}")
    return connector
