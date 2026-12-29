"""Small Tuya cloud client: token, map links and map files."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from typing import Any
import uuid

import aiohttp

from .const import LINK_LIFETIME

TIMEOUT = aiohttp.ClientTimeout(total=30)
MAX_FILE = 8_000_000
AUTH_CODES = {1001, 1002, 1004, 1005, 2009}
TOKEN_CODES = {1010, 1011}


class TuyaError(Exception):
    """Tuya refused the request or could not be reached."""

    def __init__(self, code: Any, message: Any) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code


class TuyaAuthError(TuyaError):
    """Access ID or Access Secret is wrong."""


class TuyaMapClient:
    """Reads the map files of one vacuum."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        server: str,
        client_id: str,
        client_secret: str,
        device_id: str,
    ) -> None:
        self._session = session
        self._server = server
        self._client_id = client_id
        self._secret = client_secret
        self._device_id = device_id
        self._token: str | None = None
        self._token_until = 0.0
        self._links: dict[int, str] = {}
        self._links_until = 0.0
        self.api_calls = 0

    async def fetch(self) -> tuple[bytes, bytes | None]:
        """Return the layout file and, when there is one, the path file."""
        reused = bool(self._links) and time.monotonic() < self._links_until
        if not reused:
            await self.refresh_links()
        try:
            return await self._files()
        except TuyaError:
            if not reused:
                raise
            await self.refresh_links()
            return await self._files()

    async def _files(self) -> tuple[bytes, bytes | None]:
        layout = await self._download(self._links[0])
        path = None
        if 1 in self._links:
            try:
                path = await self._download(self._links[1])
            except TuyaError:
                path = None
        return layout, path

    async def refresh_links(self) -> None:
        """Ask Tuya for new links to the map files."""
        self._links = {}
        url = f"/v1.0/users/sweepers/file/{self._device_id}/realtime-map"
        result = await self._with_token("GET", url)
        links: dict[int, str] = {}
        for index, item in enumerate(result if isinstance(result, list) else []):
            if not isinstance(item, dict):
                continue
            link = item.get("map_url")
            if isinstance(link, str) and link.startswith("https://"):
                kind = item.get("map_type", index)
                links.setdefault(kind if isinstance(kind, int) else index, link)
        if 0 not in links:
            raise TuyaError("no_map", "Tuya has no map for this vacuum")
        self._links = links
        self._links_until = time.monotonic() + LINK_LIFETIME

    async def _access_token(self) -> str:
        if self._token and time.monotonic() < self._token_until:
            return self._token
        result = await self._call("GET", "/v1.0/token?grant_type=1")
        if not isinstance(result, dict) or not result.get("access_token"):
            raise TuyaError("no_token", "Tuya sent no access token")
        self._token = str(result["access_token"])
        self._token_until = time.monotonic() + int(result.get("expire_time") or 3600) - 60
        return self._token

    async def properties(self) -> dict[str, Any]:
        """Return the current value of every property of the vacuum."""
        result = await self._with_token(
            "GET", f"/v2.0/cloud/thing/{self._device_id}/shadow/properties"
        )
        items = result.get("properties") if isinstance(result, dict) else None
        return {
            str(item["code"]): item.get("value")
            for item in (items if isinstance(items, list) else [])
            if isinstance(item, dict) and item.get("code")
        }

    async def set_property(self, code: str, value: Any) -> None:
        """Change one property of the vacuum."""
        await self._with_token(
            "POST",
            f"/v2.0/cloud/thing/{self._device_id}/shadow/properties/issue",
            json.dumps({"properties": json.dumps({code: value})}),
        )

    async def _with_token(self, method: str, path: str, body: str = "") -> Any:
        try:
            return await self._call(method, path, await self._access_token(), body)
        except TuyaError as err:
            if err.code not in TOKEN_CODES:
                raise
        self._token = None
        return await self._call(method, path, await self._access_token(), body)

    async def _call(
        self, method: str, path: str, token: str = "", content: str = ""
    ) -> Any:
        now, nonce = str(int(time.time() * 1000)), uuid.uuid4().hex
        to_sign = f"{method}\n{hashlib.sha256(content.encode()).hexdigest()}\n\n{path}"
        sign = hmac.new(
            self._secret.encode(),
            (self._client_id + token + now + nonce + to_sign).encode(),
            hashlib.sha256,
        ).hexdigest().upper()
        headers = {
            "client_id": self._client_id,
            "t": now,
            "nonce": nonce,
            "sign": sign,
            "sign_method": "HMAC-SHA256",
            "Content-Type": "application/json",
        }
        if token:
            headers["access_token"] = token
        self.api_calls += 1
        try:
            async with self._session.request(
                method,
                self._server + path,
                headers=headers,
                data=content.encode() if content else None,
                timeout=TIMEOUT,
            ) as response:
                body = json.loads(await response.read())
        except (aiohttp.ClientError, TimeoutError, ValueError) as err:
            raise TuyaError("connection", type(err).__name__) from err
        if not isinstance(body, dict) or not body.get("success"):
            body = body if isinstance(body, dict) else {}
            code = body.get("code")
            kind = TuyaAuthError if code in AUTH_CODES else TuyaError
            raise kind(code, body.get("msg"))
        return body.get("result")

    async def _download(self, url: str) -> bytes:
        # The link itself gives access to the map, so it never goes into an error.
        try:
            async with self._session.get(url, timeout=TIMEOUT) as response:
                if response.status != 200:
                    raise TuyaError("download", f"HTTP {response.status}")
                if int(response.headers.get("Content-Length") or 0) > MAX_FILE:
                    raise TuyaError("download", "file is too large")
                return await response.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TuyaError("download", type(err).__name__) from None
