"""Local MAC vendor lookup with periodic IEEE registry downloads."""
import asyncio
import csv
import io
import json
import logging
import re
from datetime import datetime, timedelta, timezone

import aiohttp
from homeassistant.helpers.storage import Store

from .mac import mac_classification

_LOGGER = logging.getLogger(__name__)
SOURCES = {
    "https://standards-oui.ieee.org/oui/oui.csv": 6,
    "https://standards-oui.ieee.org/oui28/mam.csv": 7,
    "https://standards-oui.ieee.org/oui36/oui36.csv": 9,
}
MIRROR = "https://raw.githubusercontent.com/jfisbein/ouidb-json/master/ouidb.json"
USER_AGENT = "HoraInfo (+https://github.com/lucaslucian/ha_oraco)"


def _parse_registry(document, size, mirror):
    """Parse a single feed outside the Home Assistant event loop."""
    if mirror:
        entries = json.loads(document)
        if not isinstance(entries, list):
            raise ValueError("Invalid OUI mirror")
        pairs = ((e.get("prefix"), (e.get("organization") or {}).get("name"))
                 for e in entries)
    else:
        rows = csv.DictReader(io.StringIO(document.decode("utf-8-sig")))
        pairs = ((row.get("Assignment"), row.get("Organization Name")) for row in rows)
    prefixes = {}
    for prefix, company in pairs:
        prefix = (prefix or "").strip().upper()
        company = (company or "").strip()
        if len(prefix) == size and re.fullmatch("[0-9A-F]+", prefix) and company:
            prefixes[prefix] = company
    # Even the smallest registry has several thousand entries.
    if len(prefixes) < 1000:
        raise ValueError("Empty or incomplete registry")
    return prefixes


def _download_error(err):
    if isinstance(err, aiohttp.ClientResponseError):
        return f"HTTP {err.status}"
    if isinstance(err, TimeoutError):
        return "Tempo esgotado"
    if isinstance(err, aiohttp.ClientSSLError):
        return "Falha de certificado ou conexão TLS"
    if isinstance(err, aiohttp.ClientConnectorError):
        return f"Falha de conexão ({type(err.os_error).__name__})"
    if isinstance(err, (ValueError, csv.Error, AttributeError, TypeError)):
        return "Arquivo inválido ou incompleto"
    return type(err).__name__


class VendorCache:
    def __init__(self, hass):
        self.store = Store(hass, 1, "ha_oraco_oui")
        self.prefixes = {}
        self.last_updated = None
        self.last_attempt = None
        self.source_status = {}

    async def load(self):
        data = await self.store.async_load() or {}
        self.prefixes = data.get("prefixes", {})
        self.last_updated = data.get("last_updated")
        self.last_attempt = data.get("last_attempt")
        self.source_status = data.get("sources", {})

    def lookup(self, mac):
        kind = mac_classification(mac)
        if kind == "locally_administered":
            return "MAC local/privado"
        if kind == "multicast":
            return "Multicast"
        value = re.sub(r"[^0-9A-Fa-f]", "", mac).upper()
        for size in (9, 7, 6):
            if value[:size] in self.prefixes:
                return self.prefixes[value[:size]]
        return "Desconhecido"

    def _fresh(self, name, now):
        status = self.source_status.get(name, {})
        if not self.prefixes or status.get("status") != "ok" or not status.get("updated"):
            return False
        try:
            age = now - datetime.fromisoformat(status["updated"])
        except (TypeError, ValueError):
            return False
        return timedelta(0) <= age < timedelta(days=30)

    async def _download(self, session, url, size, name):
        mirror = url == MIRROR
        headers = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json, */*" if mirror else "text/csv, application/octet-stream, */*",
        }
        try:
            async with session.get(url, headers=headers, timeout=90 if mirror else 45) as response:
                response.raise_for_status()
                document = await response.read()
            prefixes = await asyncio.to_thread(_parse_registry, document, size, mirror)
        except (aiohttp.ClientError, OSError, ValueError, csv.Error, AttributeError, TypeError) as err:
            error = _download_error(err)
            self.source_status[name] = {"status": "failed", "error": error}
            _LOGGER.warning("HoraInfo OUI download failed for %s: %s", url, error)
            return {}
        self.source_status[name] = {
            "status": "ok", "count": len(prefixes), "updated": self.last_attempt
        }
        return prefixes

    async def refresh(self, session):
        """Retry missing registries independently of successful monthly downloads."""
        now = datetime.now(timezone.utc)
        pending = []
        for url, size in SOURCES.items():
            name = url.rsplit("/", 1)[-1]
            if not self._fresh(name, now):
                pending.append((url, size, name))
        if not pending:
            return 0

        self.last_attempt = now.isoformat()
        found = {}
        for url, size, name in pending:
            entries = await self._download(session, url, size, name)
            # The mirror only contains MA-L, even when MA-M or MA-S succeeded.
            if size == 6:
                if entries:
                    self.source_status.pop("github_oui_mirror", None)
                elif not self._fresh("github_oui_mirror", now):
                    entries = await self._download(session, MIRROR, size, "github_oui_mirror")
            found.update(entries)

        if found:
            if len(pending) == len(SOURCES) and all(
                status["status"] == "ok" for status in self.source_status.values()
            ):
                self.prefixes = found
            else:
                self.prefixes.update(found)
            self.last_updated = datetime.now(timezone.utc).isoformat()
        await self.store.async_save({"prefixes": self.prefixes, "last_updated": self.last_updated,
                                     "last_attempt": self.last_attempt, "sources": self.source_status})
        return len(self.prefixes) if found else 0
