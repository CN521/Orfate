import os
import re
import time
from functools import cache
from threading import Lock

import httpx

API_VERSION = "2026-10"
MAX_ATTEMPTS = 5
SHOP = re.compile(r"[a-z0-9][a-z0-9-]*\.myshopify\.com")


class ShopifyError(Exception):
    def __init__(self, code, *, retryable=False, delay=0):
        super().__init__(code)
        self.code, self.retryable, self.delay = code, retryable, delay


class ShopifyClient:
    def __init__(
        self,
        shop,
        *,
        token=None,
        client_id=None,
        client_secret=None,
        transport=None,
        clock=time.monotonic,
        sleep=time.sleep,
    ):
        if not SHOP.fullmatch(shop) or not (token or (client_id and client_secret)):
            raise ShopifyError("shopify_configuration")
        self.origin = f"https://{shop}"
        self.endpoint = f"{self.origin}/admin/api/{API_VERSION}/graphql.json"
        self.http = httpx.Client(
            transport=transport, timeout=8, follow_redirects=False, trust_env=False
        )
        self.token = token
        self.client_id, self.client_secret = client_id, client_secret
        self.token_until = float("inf") if token else 0
        self.clock, self.sleep = clock, sleep
        self.cost = {}
        self.budget = None
        self.lock = Lock()

    def _token(self):
        if self.token and self.clock() < self.token_until:
            return self.token
        response = self.http.post(
            self.origin + "/admin/oauth/access_token",
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
        )
        if response.status_code != 200:
            raise ShopifyError(
                "shopify_auth",
                retryable=response.status_code >= 500 or response.status_code == 429,
            )
        try:
            token = response.json()
            value, expires = token["access_token"], token["expires_in"]
            if not isinstance(value, str) or not value or type(expires) is not int:
                raise ValueError
        except (ValueError, TypeError, KeyError) as error:
            raise ShopifyError("shopify_auth_response", retryable=True) from error
        self.token = value
        self.token_until = self.clock() + max(0, expires - 120)
        return self.token

    def _delay(self, query):
        if self.budget:
            available, maximum, per_second, timestamp = self.budget
            estimated = min(
                maximum, available + (self.clock() - timestamp) * per_second
            )
            return max(0, (self.cost.get(query, 10) - estimated) / per_second)
        return 0

    def _update_budget(self, query, result):
        cost = result.get("extensions", {}).get("cost") or {}
        throttle = cost.get("throttleStatus") or {}
        if isinstance(cost.get("requestedQueryCost"), int):
            self.cost[query] = cost["requestedQueryCost"]
        if (
            all(
                isinstance(throttle.get(key), (float, int))
                for key in ("currentlyAvailable", "maximumAvailable", "restoreRate")
            )
            and throttle["restoreRate"] > 0
        ):
            self.budget = (
                throttle["currentlyAvailable"],
                throttle["maximumAvailable"],
                throttle["restoreRate"],
                self.clock(),
            )

    def _request(self, query, variables):
        try:
            response = self.http.post(
                self.endpoint,
                json={"query": query, "variables": variables},
                headers={"X-Shopify-Access-Token": self._token()},
            )
        except httpx.TransportError as error:
            raise ShopifyError("shopify_transport", retryable=True) from error
        if response.status_code == 429 or response.status_code >= 500:
            try:
                wait = float(response.headers.get("Retry-After", "0"))
            except ValueError:
                wait = 0
            raise ShopifyError(
                "shopify_unavailable", retryable=True, delay=max(0, min(wait, 120))
            )
        if response.status_code != 200:
            raise ShopifyError("shopify_http_error")
        if response.headers.get("X-Shopify-API-Version", API_VERSION) != API_VERSION:
            raise ShopifyError("shopify_api_version")
        try:
            result = response.json()
        except ValueError as error:
            raise ShopifyError("shopify_response", retryable=True) from error
        if not isinstance(result, dict):
            raise ShopifyError("shopify_response", retryable=True)
        self._update_budget(query, result)
        if result.get("errors"):
            codes = {
                item.get("extensions", {}).get("code") for item in result["errors"]
            }
            if codes == {"THROTTLED"}:
                raise ShopifyError(
                    "shopify_throttled", retryable=True, delay=self._delay(query)
                )
            raise ShopifyError(
                "shopify_graphql", retryable=codes == {"INTERNAL_SERVER_ERROR"}
            )
        if not isinstance(result.get("data"), dict):
            raise ShopifyError("shopify_response", retryable=True)
        return result["data"]

    def execute(self, query, variables, *, attempts=MAX_ATTEMPTS):
        for attempt in range(attempts):
            try:
                with self.lock:
                    delay = self._delay(query)
                    if delay and attempts == 1:
                        raise ShopifyError(
                            "shopify_budget", retryable=True, delay=delay
                        )
                    if delay:
                        self.sleep(delay)
                    return self._request(query, variables)
            except ShopifyError as error:
                if not error.retryable or attempt + 1 == attempts:
                    raise
                self.sleep(max(error.delay, 2**attempt))


@cache
def configured_client():
    return ShopifyClient(
        os.environ.get("ORFATE_SHOPIFY_SHOP_DOMAIN", ""),
        token=os.environ.get("ORFATE_SHOPIFY_ADMIN_TOKEN"),
        client_id=os.environ.get("ORFATE_SHOPIFY_CLIENT_ID"),
        client_secret=os.environ.get("ORFATE_SHOPIFY_CLIENT_SECRET"),
    )
