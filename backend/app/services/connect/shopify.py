"""Reads products, stock and orders from a shop's own Shopify store (GraphQL Admin API). It never changes the store.

The owner makes an app for their own store in Shopify's Dev Dashboard and gives Decisionai its client ID and secret; the
"client credentials" grant turns them into a token that lasts a day. An older admin-made token (shpat_...) works too.
Shopify shows an app only the last 60 days of orders unless it approved read_all_orders, so older sales come from the
orders export (Upload data).
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import httpx

from ...config import settings
from ...ml.cleaning import GOVERNORATE
from .bundle import Bundle, option_kind
from .vault import ConnectError

CAIRO = ZoneInfo("Africa/Cairo")
SHOP = re.compile(r"^[a-z0-9][a-z0-9-]*\.myshopify\.com$")
SOLD = {"PAID", "PARTIALLY_PAID", "PARTIALLY_REFUNDED", "REFUNDED"}
PRODUCTS = """query($first:Int!,$after:String){productVariants(first:$first,after:$after){pageInfo{hasNextPage endCursor}
nodes{legacyResourceId sku price inventoryQuantity selectedOptions{name value} inventoryItem{unitCost{amount} tracked}
product{title productType status}}}}"""
LINE = """quantity currentQuantity sku name title discountedUnitPriceAfterAllDiscountsSet{shopMoney{amount}} variant{legacyResourceId}"""
ORDERS = """query($first:Int!,$after:String,$q:String){orders(first:$first,after:$after,query:$q,sortKey:UPDATED_AT){
pageInfo{hasNextPage endCursor} nodes{id name processedAt updatedAt cancelledAt displayFinancialStatus displayFulfillmentStatus
paymentGatewayNames sourceName currentTotalPriceSet{shopMoney{amount}} totalPriceSet{shopMoney{amount}}
totalShippingPriceSet{shopMoney{amount}} refunds(first:10){createdAt} %s
lineItems(first:50){pageInfo{hasNextPage endCursor} nodes{""" + LINE + """}}}}}"""
PERSON = "customer{legacyResourceId} shippingAddress{province}"
MORE = "query($id:ID!,$after:String){order(id:$id){lineItems(first:100,after:$after){pageInfo{hasNextPage endCursor} nodes{" + LINE + "}}}}"


def shop_domain(text: str) -> str:
    """Accepts my-shop, my-shop.myshopify.com or the admin link. Only *.myshopify.com is ever called."""
    s = (text or "").strip().lower()
    m = re.search(r"admin\.shopify\.com/store/([a-z0-9-]+)", s)
    s = f"{m.group(1)}.myshopify.com" if m else re.sub(r"^https?://", "", s).split("/")[0]
    if s and "." not in s:
        s += ".myshopify.com"
    if not SHOP.match(s):
        raise ConnectError("Use your store's Shopify address, like my-shop.myshopify.com (Shopify admin > Settings > Domains).")
    return s


def _money(bag) -> float:
    return float(((bag or {}).get("shopMoney") or {}).get("amount") or 0)


def _local(iso: str) -> datetime:
    return datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(CAIRO).replace(tzinfo=None)


class Shopify:
    def __init__(self, shop: str, client_id: str, secret: str, transport: httpx.BaseTransport | None = None, wait=time.sleep):
        self.shop, self.client_id, self.secret, self.wait = shop_domain(shop), client_id.strip(), secret.strip(), wait
        self.http = httpx.Client(timeout=40, transport=transport, follow_redirects=False)
        self.token: str | None = None

    def _login(self) -> None:
        if self.secret.startswith(("shpat_", "shpca_")):
            self.token = self.secret
            return
        if not self.client_id:
            raise ConnectError("Enter the app's Client ID and Client secret from Shopify's Dev Dashboard (Settings).")
        try:
            r = self.http.post(f"https://{self.shop}/admin/oauth/access_token", data={
                "grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.secret})
        except httpx.HTTPError as e:
            raise ConnectError("Shopify could not be reached. Try again in a few minutes.") from e
        if r.status_code == 404:
            raise ConnectError(f"Shopify has no store at {self.shop}. Check the address.")
        if r.status_code >= 400 or "json" not in r.headers.get("content-type", ""):
            if "shop_not_permitted" in r.text:
                raise ConnectError("The app and the store are in different Shopify organisations. Make the app from the store "
                                   "owner's own account, then try again.")
            raise ConnectError("Shopify did not accept the Client ID and secret. Check both, and that the app is installed on the store.")
        self.token = r.json().get("access_token")
        if not self.token:
            raise ConnectError("Shopify did not return an access token. Check that the app is installed on the store.")

    def query(self, q: str, variables: dict | None = None) -> dict:
        if self.token is None:
            self._login()
        for attempt in range(8):
            try:
                r = self.http.post(f"https://{self.shop}/admin/api/{settings.shopify_api_version}/graphql.json",
                                   json={"query": q, "variables": variables or {}}, headers={"X-Shopify-Access-Token": self.token})
            except httpx.HTTPError as e:
                if attempt < 3:
                    self.wait(2 ** attempt)
                    continue
                raise ConnectError("Shopify could not be reached. Try again in a few minutes.") from e
            if r.status_code == 429 or r.status_code >= 500:
                self.wait(min(2 ** attempt, 20))
                continue
            if r.status_code in (401, 403):
                raise ConnectError("Shopify refused the key. Check that the app is still installed, or connect again.")
            if r.status_code >= 400:
                raise ConnectError(f"Shopify answered with an error ({r.status_code}).")
            body = r.json()
            errors = body.get("errors") or []
            codes = {(e.get("extensions") or {}).get("code") for e in errors if isinstance(e, dict)}
            if "THROTTLED" in codes:
                self.wait(min(2 ** attempt, 20))
                continue
            if errors:
                raise GraphError(codes, "; ".join(str(e.get("message", e)) if isinstance(e, dict) else str(e) for e in errors)[:300])
            return body["data"]
        raise ConnectError("Shopify is busy right now. The next sync will carry on.")

    def _pages(self, gql: str, field: str, size: int, **extra):
        """Every page of a list; when Shopify says a page costs too much, ask for smaller ones."""
        after = None
        while True:
            try:
                page = self.query(gql, {"first": size, "after": after, **extra})[field]
            except GraphError as e:
                if "MAX_COST_EXCEEDED" in e.codes and size > 1:
                    size = max(1, size // 2)
                    continue
                raise
            yield from page["nodes"]
            if not page["pageInfo"]["hasNextPage"]:
                return
            after = page["pageInfo"]["endCursor"]

    def check(self) -> dict:
        try:
            d = self.query("{shop{name currencyCode} currentAppInstallation{accessScopes{handle}}}")
        except GraphError as e:
            raise ConnectError(f"Shopify answered: {e}") from e
        scopes = {s["handle"] for s in d["currentAppInstallation"]["accessScopes"]}
        have = scopes | {s.replace("write_", "read_") for s in scopes}
        missing = [s for s in ("read_products", "read_inventory", "read_orders") if s not in have]
        if missing:
            raise ConnectError("The app needs more access. Add these scopes in the Dev Dashboard and install it again: " + ", ".join(missing))
        if d["shop"]["currencyCode"] != "EGP":
            raise ConnectError(f"This store sells in {d['shop']['currencyCode']}. Decisionai works in Egyptian pounds only for now.")
        return {"name": d["shop"]["name"], "all_orders": "read_all_orders" in scopes}

    def fetch(self, since: datetime | None) -> Bundle:
        b = Bundle("Shopify")
        info = self.check()
        code_of = self._products(b)
        q = f"updated_at:>='{since.strftime('%Y-%m-%dT%H:%M:%SZ')}'" if since else None
        try:
            self._orders(b, code_of, q, PERSON)
        except GraphError as e:
            if "ACCESS_DENIED" not in e.codes:
                raise ConnectError(f"Shopify answered: {e}") from e
            b.lines, b.deliveries, b.seen_orders = [], [], set()       # no access to customer data: read the orders without it
            try:
                self._orders(b, code_of, q, "")
            except GraphError as e2:
                raise ConnectError(f"Shopify answered: {e2}") from e2
            b.notes.append("no_customer_data")
        if not info["all_orders"]:
            b.notes.append("sixty_days")
        return b

    def _products(self, b: Bundle) -> dict[str, str]:
        code_of, used = {}, set()
        try:
            for v in self._pages(PRODUCTS, "productVariants", 100):
                p, rid = v["product"], str(v["legacyResourceId"])
                code = (v.get("sku") or "").strip().upper()[:40]
                if not code or code in used:                   # no code, or two variants share one: use Shopify's own number
                    code = f"SH-{rid}"
                used.add(code)
                code_of[rid] = code
                b.codes.add(code)
                opts = [o for o in v.get("selectedOptions") or [] if o["value"] != "Default Title"]
                name = p["title"] + (" - " + " / ".join(o["value"] for o in opts) if opts else "")
                cost = ((v.get("inventoryItem") or {}).get("unitCost") or {}).get("amount")
                b.products.append({"product_id": code, "description": name[:200], "category": p.get("productType") or "",
                                   "cost": float(cost or 0), "price": float(v.get("price") or 0), "active": p.get("status") == "ACTIVE"})
                kinds = {option_kind(o["name"]): o["value"] for o in opts}
                if kinds.get("size") or kinds.get("colour"):
                    b.variants.append({"product_id": code, "style": p["title"][:200], "size": (kinds.get("size") or "")[:30],
                                       "colour": (kinds.get("colour") or "")[:40]})
                if (v.get("inventoryItem") or {}).get("tracked", True):
                    b.stock[code] = (max(0.0, float(v.get("inventoryQuantity") or 0)), None)
        except GraphError as e:
            raise ConnectError(f"Shopify answered: {e}") from e
        return code_of

    def _orders(self, b: Bundle, code_of: dict, q: str | None, person: str) -> None:
        for o in self._pages(ORDERS % person, "orders", 20, q=q):
            items = list(o["lineItems"]["nodes"])
            page = o["lineItems"]["pageInfo"]
            while page["hasNextPage"]:
                more = self.query(MORE, {"id": o["id"], "after": page["endCursor"]})["order"]["lineItems"]
                items += more["nodes"]
                page = more["pageInfo"]
            order_lines(b, o, items, code_of)


class GraphError(Exception):
    def __init__(self, codes, message):
        super().__init__(message)
        self.codes = codes


def _payment(gateways: list[str]) -> str:
    g = " ".join(gateways or []).lower()
    if "cash on delivery" in g or "cod" in g.split() or "الدفع عند الاستلام" in g:
        return "Cash on delivery"
    if "cash" in g:
        return "Cash"
    return "Card" if g else ""


def _area(province: str) -> str:
    p = (province or "").strip()
    return GOVERNORATE.get(p, GOVERNORATE.get(p.lower(), p))[:60]


def order_lines(b: Bundle, o: dict, items: list[dict], code_of: dict) -> None:
    """One Shopify order as sales lines, plus how its delivery went.

    A cancelled order is not a sale. Cash on delivery stays "pending" in Shopify until the money comes in, so a shipped
    order counts as a sale straight away. A shipped order that was then cancelled or voided (or refunded, when paid at the door) was refused.
    """
    rec = o["name"].lstrip("#")[:60]
    b.seen_orders.add(rec)
    fin, ful = o.get("displayFinancialStatus") or "", o.get("displayFulfillmentStatus") or ""
    shipped, cancelled = ful in ("FULFILLED", "PARTIALLY_FULFILLED"), bool(o.get("cancelledAt"))
    pay, when = _payment(o.get("paymentGatewayNames")), _local(o["processedAt"])
    till = (o.get("sourceName") or "") == "pos"
    cust = str((o.get("customer") or {}).get("legacyResourceId") or "")
    area = _area((o.get("shippingAddress") or {}).get("province") or "")
    units: dict[str, int] = {}
    base = {"record_id": rec, "original_invoice_id": "", "customer_id": cust, "payment_method": pay,
            "channel": "Showroom" if till else "Website", "governorate": area}
    sold = not cancelled and (fin in SOLD or (shipped and fin not in ("VOIDED", "EXPIRED")))
    refund_dates = [r["createdAt"] for r in o.get("refunds") or []]
    back = _local(max(refund_dates)) if refund_dates else when
    for it in items:
        rid = str((it.get("variant") or {}).get("legacyResourceId") or "")
        code = code_of.get(rid) or (it.get("sku") or "").strip().upper()[:40]
        if not code:                                       # a product deleted from the store, or a custom item
            code = "SH-" + re.sub(r"\W+", "-", it.get("title") or "item").strip("-").upper()[:36]
        if code not in b.codes:
            b.codes.add(code)
            b.products.append({"product_id": code, "description": (it.get("name") or code)[:200], "category": "", "cost": 0.0,
                               "price": _money(it.get("discountedUnitPriceAfterAllDiscountsSet")), "active": False})
        qty, price = int(it["quantity"]), round(_money(it.get("discountedUnitPriceAfterAllDiscountsSet")), 2)
        units[code] = units.get(code, 0) + qty
        if not sold or qty <= 0:
            continue
        b.lines.append({**base, "line_type": "sale", "invoice_datetime": when, "product_id": code, "quantity": qty,
                        "unit_price_egp": price, "line_total_egp": round(qty * price, 2)})
        returned = qty - int(it.get("currentQuantity", qty))
        if returned > 0:
            b.lines.append({**base, "line_type": "return", "invoice_datetime": back, "product_id": code, "quantity": -returned,
                            "unit_price_egp": price, "line_total_egp": round(-returned * price, 2)})
    ship = _money(o.get("totalShippingPriceSet"))
    if sold and ship > 0:
        b.lines.append({**base, "line_type": "shipping", "invoice_datetime": when, "product_id": "", "quantity": 1,
                        "unit_price_egp": ship, "line_total_egp": ship})
    if till:
        return
    if shipped and (cancelled or fin == "VOIDED" or (fin == "REFUNDED" and pay == "Cash on delivery")):
        status = "refused"
    elif cancelled or fin in ("VOIDED", "EXPIRED"):
        status = "dropped"                                 # cancelled before it left the shop: no delivery to count
    elif shipped and (fin == "PAID" or pay != "Cash on delivery"):
        status = "delivered"
    else:
        status = "pending"
    b.deliveries.append({"order_id": rec, "source": "shopify", "order_date": when.date(), "status": status,
                         "cod": pay == "Cash on delivery", "value_egp": round(_money(o.get("totalPriceSet")), 2),
                         "governorate": area, "customer_id": cust, "items": [[c, n] for c, n in units.items()]})


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
