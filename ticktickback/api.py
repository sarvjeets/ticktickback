"""TickTick Open API client (read-only for backups).

Authentication is OAuth2 with a personal TickTick developer app:
- Create the app at https://developer.ticktick.com/manage (free, works on
  the free plan). Scopes: ``tasks:read`` is all a backup needs.
  Register redirect URI ``http://localhost:8080/callback`` (the default;
  ``--redirect-uri`` overrides it).
- ``ticktickback auth`` prints the authorize URL; you approve it in a browser
  and paste the ``code`` back. Tokens are exchanged and stored in a file
  only you can read (mode 0600). The access token is refreshed automatically.
- The token file lives in YOUR scope (e.g. ~/.config/ticktickback/) and is read
  by the backup timer running as your user. Nothing here ever prints a token.

Rate limits (documented by TickTick): 100 requests/minute, 300/5 minutes.
The client throttles to one request per 0.7s and retries once on 429.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request

API_BASE = "https://api.ticktick.com/open/v1"
AUTH_URL = "https://ticktick.com/oauth/authorize"
TOKEN_URL = "https://ticktick.com/oauth/token"

DEFAULT_CONFIG_DIR = os.path.expanduser("~/.config/ticktickback")
DEFAULT_TOKEN_FILE = os.path.join(DEFAULT_CONFIG_DIR, "tokens.json")
DEFAULT_CONFIG_FILE = os.path.join(DEFAULT_CONFIG_DIR, "config.json")

# Smallest gap between API calls; keeps us under 100/minute with margin.
MIN_INTERVAL = 0.7


class TickTickError(RuntimeError):
    pass


class TokenStore:
    """Tokens on disk, readable only by the owner."""

    def __init__(self, path: str = DEFAULT_TOKEN_FILE):
        self.path = path

    def load(self) -> dict | None:
        try:
            with open(self.path) as f:
                return json.load(f)
        except (FileNotFoundError, json.JSONDecodeError):
            return None

    def save(self, tokens: dict) -> None:
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        with open(self.path, "w") as f:
            json.dump(tokens, f, indent=2)
        os.chmod(self.path, 0o600)

    def check_permissions(self) -> str | None:
        """Warn if the token file is readable by anyone but the owner."""
        try:
            mode = os.stat(self.path).st_mode & 0o777
        except FileNotFoundError:
            return None
        if mode & 0o077:
            return (
                f"WARNING: token file {self.path} has mode {mode:03o}; "
                "run `chmod 600` on it — anyone on this machine can read it."
            )
        return None


class Client:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        token_store: TokenStore | None = None,
    ):
        self.client_id = client_id
        self.client_secret = client_secret
        self.tokens = token_store or TokenStore()
        self._last_call = 0.0

    # -- auth ---------------------------------------------------------
    def authorize_url(self, redirect_uri: str, scope: str = "tasks:read") -> str:
        params = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "response_type": "code",
                "redirect_uri": redirect_uri,
                "scope": scope,
            }
        )
        return f"{AUTH_URL}?{params}"

    def exchange_code(self, code: str, redirect_uri: str) -> dict:
        data = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "code": code,
                "grant_type": "authorization_code",
                "redirect_uri": redirect_uri,
            }
        ).encode()
        tokens = self._raw_post(TOKEN_URL, data)
        tokens["obtained_at"] = int(time.time())
        self.tokens.save(tokens)
        return tokens

    def _refresh(self) -> dict:
        saved = self.tokens.load() or {}
        refresh_token = saved.get("refresh_token")
        if not refresh_token:
            raise TickTickError("no refresh token; run `ticktickback auth` first")
        data = urllib.parse.urlencode(
            {
                "client_id": self.client_id,
                "client_secret": self.client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            }
        ).encode()
        tokens = self._raw_post(TOKEN_URL, data)
        tokens["refresh_token"] = tokens.get("refresh_token", refresh_token)
        tokens["obtained_at"] = int(time.time())
        self.tokens.save(tokens)
        return tokens

    # -- HTTP ---------------------------------------------------------
    def _throttle(self) -> None:
        wait = MIN_INTERVAL - (time.time() - self._last_call)
        if wait > 0:
            time.sleep(wait)
        self._last_call = time.time()

    @staticmethod
    def _raw_post(url: str, data: bytes) -> dict:
        request = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/x-www-form-urlencoded"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                return json.load(response)
        except urllib.error.HTTPError as exc:
            raise TickTickError(f"POST {url} failed: {exc.code} {exc.read()[:300]!r}")

    def _request(self, method: str, path: str, body: dict | None = None) -> dict | list:
        saved = self.tokens.load() or {}
        access_token = saved.get("access_token")
        if not access_token:
            raise TickTickError("no access token; run `ticktickback auth` first")
        for attempt in range(2):
            self._throttle()
            payload = json.dumps(body).encode() if body is not None else None
            request = urllib.request.Request(
                API_BASE + path,
                data=payload,
                method=method,
                headers={
                    "Authorization": f"Bearer {access_token}",
                    "Content-Type": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    return json.load(response)
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    access_token = self._refresh().get("access_token", "")
                    continue
                if exc.code == 429 and attempt == 0:
                    time.sleep(60)
                    continue
                raise TickTickError(
                    f"{method} {path} failed: {exc.code} {exc.read()[:300]!r}"
                )
        raise TickTickError(f"{method} {path} failed after retry")

    def get(self, path: str) -> dict | list:
        return self._request("GET", path)

    def post(self, path: str, body: dict) -> dict | list:
        return self._request("POST", path, body)

    # -- API ----------------------------------------------------------
    def list_projects(self) -> list[dict]:
        """All projects (lists). Each has id, name, kind (TASK/NOTE), ..."""
        result = self.get("/project")
        assert isinstance(result, list)
        return result

    def project_data(self, project_id: str) -> dict:
        """Open tasks + columns for one project: {tasks: [...], columns: [...]}."""
        result = self.get(f"/project/{project_id}/data")
        assert isinstance(result, dict)
        return result

    def list_completed(
        self, project_ids: list[str], start_date: str, end_date: str
    ) -> list[dict]:
        """Completed tasks in a date window (at most 200 per call).

        Dates are ``YYYY-MM-DD``. The window is on completedTime.
        """
        result = self.post(
            "/task/completed",
            {"projectIds": project_ids, "startDate": start_date, "endDate": end_date},
        )
        assert isinstance(result, list)
        return result
