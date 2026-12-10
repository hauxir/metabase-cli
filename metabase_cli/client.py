import os
import re
import shutil
import subprocess
import sys
from collections.abc import Generator
from typing import Any
from urllib.parse import urlsplit

import httpx


def service_token_headers() -> dict[str, str]:
    """Cloudflare Access service-token headers, for a server behind Access.

    Set CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET to send them with every
    request (for machines without a browser); leave both unset otherwise.
    """
    client_id = os.environ.get("CF_ACCESS_CLIENT_ID")
    client_secret = os.environ.get("CF_ACCESS_CLIENT_SECRET")
    if bool(client_id) != bool(client_secret):
        raise SystemExit("Set both CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET, or neither.")
    if not client_id or not client_secret:
        return {}
    return {"CF-Access-Client-Id": client_id, "CF-Access-Client-Secret": client_secret}


def _is_access_login_redirect(response: httpx.Response) -> bool:
    if not response.is_redirect:
        return False
    location = response.headers.get("location", "")
    return "cloudflareaccess.com" in location or "/cdn-cgi/access/login" in location


# A line that is nothing but a JWT: the token `cloudflared access login` prints.
_JWT_LINE = re.compile(r"^\s*[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\s*$")


def _run_login(app_url: str) -> None:
    """Run `cloudflared access login`, passing its output on without the token.

    Its output goes to stderr, line by line as it comes, so the login URL shows
    up while it waits (for when no browser opens, e.g. over SSH) and nothing
    mixes with this CLI's own output. The token it prints when done is left
    out: it would end up in terminal scrollback and logs, and the CLI reads it
    from cloudflared itself afterwards.
    """
    with subprocess.Popen(["cloudflared", "access", "login", app_url], stdout=subprocess.PIPE, text=True) as proc:
        assert proc.stdout is not None
        for line in proc.stdout:
            if _JWT_LINE.match(line):
                line = "(token hidden)\n"
            print(line, end="", file=sys.stderr, flush=True)


class CloudflareAccessLogin(httpx.Auth):
    """Sign in to Cloudflare Access through cloudflared, when the server asks.

    A server behind Access answers a request without credentials with a
    redirect to its login page. Then this takes the user's Access token from
    cloudflared, running `cloudflared access login` (which opens the browser)
    when there is none yet or it has expired, and sends the request again with
    it. A server that is not behind Access never triggers any of this.
    """

    requires_request_body = True

    def __init__(self, base_url: str) -> None:
        parts = urlsplit(base_url)
        self.app_url = f"{parts.scheme}://{parts.netloc}"
        self.token: str | None = None

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        if self.token:
            request.headers["cf-access-token"] = self.token
        response = yield request
        if not _is_access_login_redirect(response):
            return
        # First the token cloudflared already has; if the server turns that
        # down too, a fresh login.
        for fresh_login in (False, True):
            self.token = self._token(fresh_login)
            request.headers["cf-access-token"] = self.token
            response = yield request
            if not _is_access_login_redirect(response):
                return
        raise SystemExit(
            f"Cloudflare Access still refuses {self.app_url} after signing in. Is your account allowed in?"
        )

    def _token(self, fresh_login: bool) -> str:
        if not shutil.which("cloudflared"):
            raise SystemExit(
                " ".join(
                    [
                        f"{self.app_url} is behind Cloudflare Access.",
                        "Install cloudflared (e.g. `brew install cloudflared`) to sign in with your browser,",
                        "or set CF_ACCESS_CLIENT_ID and CF_ACCESS_CLIENT_SECRET.",
                    ]
                )
            )
        if not fresh_login and (token := self._stored_token()):
            return token
        print(f"Signing in to Cloudflare Access for {self.app_url} in your browser...", file=sys.stderr)
        _run_login(self.app_url)
        token = self._stored_token()
        if not token:
            raise SystemExit(f"Signing in to Cloudflare Access for {self.app_url} did not finish.")
        return token

    def _stored_token(self) -> str | None:
        result = subprocess.run(
            ["cloudflared", "access", "token", f"-app={self.app_url}"],
            capture_output=True,
            text=True,
            check=False,
        )
        token = result.stdout.strip()
        # A JWT; anything else is cloudflared saying there is no valid token.
        return token if result.returncode == 0 and token.count(".") == 2 else None


class MetabaseClient:
    def __init__(self, base_url: str, token: str | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        service_token = service_token_headers()
        self._client = httpx.Client(
            timeout=120.0,
            headers=service_token,
            # Without a service token, sign in through cloudflared if the server is behind Access.
            auth=None if service_token else CloudflareAccessLogin(self.base_url),
        )

    def _headers(self) -> dict[str, str]:
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if self.token:
            if self.token.startswith("mb_"):
                headers["x-api-key"] = self.token
            else:
                headers["X-Metabase-Session"] = self.token
        return headers

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any] | list[Any]:
        response = self._client.get(f"{self.base_url}{path}", headers=self._headers(), params=params)
        response.raise_for_status()
        return response.json()  # type: ignore[no-any-return]

    def _post(self, path: str, data: dict[str, Any] | None = None) -> dict[str, Any]:
        response = self._client.post(f"{self.base_url}{path}", json=data or {}, headers=self._headers())
        response.raise_for_status()
        return response.json()  # type: ignore[no-any-return]

    def _put(self, path: str, data: dict[str, Any]) -> dict[str, Any]:
        response = self._client.put(f"{self.base_url}{path}", json=data, headers=self._headers())
        response.raise_for_status()
        return response.json()  # type: ignore[no-any-return]

    def _delete(self, path: str) -> dict[str, Any] | None:
        response = self._client.delete(f"{self.base_url}{path}", headers=self._headers())
        response.raise_for_status()
        if response.content:
            return response.json()  # type: ignore[no-any-return]
        return None

    # Authentication
    def login(self, username: str, password: str) -> str:
        response = self._client.post(
            f"{self.base_url}/api/session",
            json={"username": username, "password": password},
            headers={"Content-Type": "application/json"},
        )
        response.raise_for_status()
        self.token = response.json()["id"]
        return self.token  # type: ignore[return-value]

    def logout(self) -> None:
        self._delete("/api/session")

    def get_current_user(self) -> dict[str, Any]:
        result = self._get("/api/user/current")
        assert isinstance(result, dict)
        return result

    # Databases
    def get_databases(self) -> list[dict[str, Any]]:
        result = self._get("/api/database")
        assert isinstance(result, dict)
        return result.get("data", [])  # type: ignore[no-any-return]

    def get_database(self, database_id: int) -> dict[str, Any]:
        result = self._get(f"/api/database/{database_id}")
        assert isinstance(result, dict)
        return result

    def get_database_tables(self, database_id: int) -> list[dict[str, Any]]:
        result = self._get(f"/api/database/{database_id}/metadata")
        assert isinstance(result, dict)
        return result.get("tables", [])  # type: ignore[no-any-return]

    # Dashboards
    def get_dashboards(self) -> list[dict[str, Any]]:
        result = self._get("/api/dashboard")
        assert isinstance(result, list)
        return result  # type: ignore[return-value]

    def get_dashboard(self, dashboard_id: int) -> dict[str, Any]:
        result = self._get(f"/api/dashboard/{dashboard_id}")
        assert isinstance(result, dict)
        return result

    def create_dashboard(self, name: str, collection_id: int | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {"name": name}
        if collection_id:
            data["collection_id"] = collection_id
        return self._post("/api/dashboard", data)

    def update_dashboard(self, dashboard_id: int, **kwargs: Any) -> dict[str, Any]:
        return self._put(f"/api/dashboard/{dashboard_id}", kwargs)

    def delete_dashboard(self, dashboard_id: int) -> None:
        self._delete(f"/api/dashboard/{dashboard_id}")

    def add_card_to_dashboard(
        self,
        dashboard_id: int,
        card_id: int,
        row: int = 0,
        col: int = 0,
        size_x: int = 4,
        size_y: int = 4,
    ) -> dict[str, Any]:
        # Get existing dashcards to preserve them
        dashboard = self.get_dashboard(dashboard_id)
        existing_cards = dashboard.get("dashcards", [])

        # Build the cards array with existing cards plus the new one
        cards = []
        for dc in existing_cards:
            cards.append({
                "id": dc.get("id"),
                "card_id": dc.get("card", {}).get("id") if dc.get("card") else None,
                "row": dc.get("row"),
                "col": dc.get("col"),
                "size_x": dc.get("size_x"),
                "size_y": dc.get("size_y"),
            })

        # Add the new card with id=-1 to indicate it's new
        cards.append({
            "id": -1,
            "card_id": card_id,
            "row": row,
            "col": col,
            "size_x": size_x,
            "size_y": size_y,
        })

        return self._put(f"/api/dashboard/{dashboard_id}/cards", {"cards": cards})

    # Cards (Saved Questions)
    def get_cards(self) -> list[dict[str, Any]]:
        result = self._get("/api/card")
        assert isinstance(result, list)
        return result  # type: ignore[return-value]

    def get_card(self, card_id: int) -> dict[str, Any]:
        result = self._get(f"/api/card/{card_id}")
        assert isinstance(result, dict)
        return result

    def create_card(
        self,
        name: str,
        database_id: int,
        query: str,
        display: str = "table",
        collection_id: int | None = None,
        visualization_settings: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "name": name,
            "display": display,
            "database_id": database_id,
            "dataset_query": {
                "type": "native",
                "database": database_id,
                "native": {"query": query},
            },
            "visualization_settings": visualization_settings or {},
        }
        if collection_id:
            data["collection_id"] = collection_id
        return self._post("/api/card", data)

    def update_card(self, card_id: int, **kwargs: Any) -> dict[str, Any]:
        return self._put(f"/api/card/{card_id}", kwargs)

    def delete_card(self, card_id: int) -> None:
        self._delete(f"/api/card/{card_id}")

    def run_card_query(self, card_id: int) -> dict[str, Any]:
        return self._post(f"/api/card/{card_id}/query")

    # Ad-hoc queries
    def run_query(self, database_id: int, query: str) -> dict[str, Any]:
        return self._post(
            "/api/dataset",
            {
                "database": database_id,
                "type": "native",
                "native": {"query": query},
            },
        )

    # Collections
    def get_collections(self) -> list[dict[str, Any]]:
        result = self._get("/api/collection")
        assert isinstance(result, list)
        return result  # type: ignore[return-value]

    def get_collection(self, collection_id: int) -> dict[str, Any]:
        result = self._get(f"/api/collection/{collection_id}")
        assert isinstance(result, dict)
        return result

    def get_collection_items(self, collection_id: int | str = "root") -> list[dict[str, Any]]:
        result = self._get(f"/api/collection/{collection_id}/items")
        assert isinstance(result, dict)
        return result.get("data", [])  # type: ignore[no-any-return]

    def create_collection(self, name: str, parent_id: int | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {"name": name}
        if parent_id:
            data["parent_id"] = parent_id
        return self._post("/api/collection", data)

    # Tables
    def get_table(self, table_id: int) -> dict[str, Any]:
        result = self._get(f"/api/table/{table_id}")
        assert isinstance(result, dict)
        return result

    def get_table_metadata(self, table_id: int) -> dict[str, Any]:
        result = self._get(f"/api/table/{table_id}/query_metadata")
        assert isinstance(result, dict)
        return result

    # Search
    def search(self, query: str, models: list[str] | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"q": query}
        if models:
            params["models"] = models
        result = self._get("/api/search", params)
        assert isinstance(result, dict)
        return result.get("data", [])  # type: ignore[no-any-return]

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "MetabaseClient":
        return self

    def __exit__(self, *_args: object) -> None:
        self.close()
