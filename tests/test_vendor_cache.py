"""Regression coverage for persisted OUI refresh state."""
import asyncio
import copy
import importlib.util
import sys
import types
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]/"custom_components"/"ha_oraco"


def make_vendor(monkeypatch):
    home=types.ModuleType("homeassistant")
    helpers=types.ModuleType("homeassistant.helpers")
    storage=types.ModuleType("homeassistant.helpers.storage")
    class Store:
        def __init__(self,hass,version,key):
            self.hass=hass
        async def async_load(self):
            return copy.deepcopy(self.hass.saved)
        async def async_save(self,data):
            self.hass.saved=copy.deepcopy(data)
    storage.Store=Store
    for name,value in (("homeassistant",home),("homeassistant.helpers",helpers),
                       ("homeassistant.helpers.storage",storage)):
        monkeypatch.setitem(sys.modules,name,value)
    package=types.ModuleType("hora_vendor_test")
    package.__path__=[str(ROOT)]
    monkeypatch.setitem(sys.modules,package.__name__,package)
    macspec=importlib.util.spec_from_file_location("hora_vendor_test.mac",ROOT/"mac.py")
    mac=importlib.util.module_from_spec(macspec)
    monkeypatch.setitem(sys.modules,macspec.name,mac)
    macspec.loader.exec_module(mac)
    spec=importlib.util.spec_from_file_location("hora_vendor_test.vendors",ROOT/"vendors.py")
    mod=importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules,spec.name,mod)
    spec.loader.exec_module(mod)
    return mod.VendorCache


class BrokenSession:
    def get(self,*_args,**_kwargs):
        class Request:
            async def __aenter__(self):
                raise OSError("offline")
            async def __aexit__(self,*_args):
                return None
        return Request()


def test_failed_oui_attempt_is_persisted_without_deleting_existing_cache(monkeypatch):
    Cache=make_vendor(monkeypatch)
    async def run():
        hass=types.SimpleNamespace(saved={
            "prefixes":{"B827EB":"Raspberry Pi"},
            "last_updated":"2026-10-01T10:00:00+00:00"})
        obj=Cache(hass)
        await obj.load()
        assert obj.last_attempt is None
        await obj.refresh(BrokenSession())
        assert obj.last_attempt
        assert obj.last_updated=="2026-10-01T10:00:00+00:00"
        assert obj.prefixes["B827EB"]=="Raspberry Pi"
        assert hass.saved["last_attempt"]==obj.last_attempt
        assert hass.saved["sources"]["github_oui_mirror"]["status"]=="failed"
        restored=Cache(hass)
        await restored.load()
        assert restored.last_attempt==obj.last_attempt
        assert restored.source_status["github_oui_mirror"]["status"]=="failed"
    asyncio.run(run())


class RegistrySession:
    def __init__(self, replies):
        self.replies = replies
        self.requests = []

    def get(self, url, **kwargs):
        import aiohttp

        name = url.rsplit("/", 1)[-1]
        self.requests.append((name, kwargs.get("headers", {})))
        reply = self.replies[name]

        class Response:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_args):
                pass

            def raise_for_status(self):
                if isinstance(reply, int):
                    raise aiohttp.ClientResponseError(None, (), status=reply)

            async def read(self):
                return reply

        return Response()


def registry(size):
    label = {6: "MA-L", 7: "MA-M", 9: "MA-S"}[size]
    rows = [f'{label},{i:0{size}X},"Vendor, {size}"' for i in range(1000)]
    return ("\ufeffRegistry,Assignment,Organization Name\n" + "\n".join(rows)).encode()


def test_refresh_identifies_client_and_retries_only_failed_registry(monkeypatch):
    import json

    Cache = make_vendor(monkeypatch)

    async def run():
        hass = types.SimpleNamespace(saved=None)
        obj = Cache(hass)
        mirror = [{"prefix": f"{i:06X}", "organization": {"name": "Mirror"}}
                  for i in range(1000)]
        session = RegistrySession({"oui.csv": 418, "mam.csv": registry(7),
                                   "oui36.csv": registry(9), "ouidb.json": json.dumps(mirror).encode()})
        assert await obj.refresh(session) == 3000
        assert all("HoraInfo" in headers["User-Agent"] for _, headers in session.requests)
        assert "HTTP 418" in obj.source_status["oui.csv"]["error"]
        assert obj.lookup("00:00:00:00:00:01") == "Vendor, 9"
        assert obj.lookup("00:00:00:FF:FF:01") == "Vendor, 7"
        assert obj.lookup("00:00:FF:FF:FF:01") == "Mirror"
        restored = Cache(hass)
        await restored.load()
        still_blocked = RegistrySession({"oui.csv": 418})
        assert await restored.refresh(still_blocked) == 0
        assert [name for name, _ in still_blocked.requests] == ["oui.csv"]
        assert restored.lookup("00:00:FF:FF:FF:01") == "Mirror"
        retry = RegistrySession({"oui.csv": registry(6)})
        assert await restored.refresh(retry) == 3000
        assert [name for name, _ in retry.requests] == ["oui.csv"]
        assert "github_oui_mirror" not in restored.source_status
        assert restored.lookup("00:00:FF:FF:FF:01") == "Vendor, 6"
        assert await restored.refresh(retry) == 0
        assert len(retry.requests) == 1
        restored.source_status["mam.csv"]["updated"] = "2020-01-01T00:00:00+00:00"
        expired = RegistrySession({"mam.csv": registry(7)})
        assert await restored.refresh(expired) == 3000
        assert [name for name, _ in expired.requests] == ["mam.csv"]

    asyncio.run(run())


def test_invalid_registry_does_not_erase_cached_prefixes(monkeypatch):
    Cache = make_vendor(monkeypatch)

    async def run():
        obj = Cache(types.SimpleNamespace(saved=None))
        obj.prefixes = {"B827EB": "Raspberry Pi", "0000001": "Old"}
        session = RegistrySession({"oui.csv": b"<html>Rejected</html>",
                                   "mam.csv": b"Assignment,Organization Name\n0000001,Truncated",
                                   "oui36.csv": registry(9), "ouidb.json": 503})
        assert await obj.refresh(session) == 1002
        assert obj.prefixes["B827EB"] == "Raspberry Pi"
        assert obj.prefixes["0000001"] == "Old"
        for name in ("oui.csv", "mam.csv"):
            assert obj.source_status[name]["status"] == "failed"
        assert "HTTP 503" in obj.source_status["github_oui_mirror"]["error"]

    asyncio.run(run())
