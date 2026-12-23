"""Reads products, stock, suppliers, till sales and sales orders from a shop's Odoo, and can add a DRAFT purchase order.

Odoo 19 and later use the JSON-2 API; older versions use XML-RPC. Both need an API key (Odoo > My profile > Account
security) and, on Odoo's own cloud, the Custom plan. Nothing in Odoo is changed except the draft order a person asks for.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import xmlrpc.client
from datetime import datetime, timezone
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import httpx

from ...config import settings
from .bundle import Bundle, option_kind
from .vault import ConnectError

CAIRO = ZoneInfo("Africa/Cairo")
PAGE = 1000


def odoo_url(text: str) -> str:
    """https address of the Odoo server. Private and local addresses are refused, so this cannot be used to reach inside our network."""
    s = (text or "").strip()
    u = urlsplit(s if "://" in s else "https://" + s)
    if u.scheme != "https" or not u.hostname or u.username:
        raise ConnectError("Use your Odoo address with https, like https://my-company.odoo.com")
    if not settings.odoo_allow_private:
        try:
            found = {i[4][0] for i in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP)}
        except OSError as e:
            raise ConnectError(f"No server was found at {u.hostname}. Check the address.") from e
        if any(not ipaddress.ip_address(a.split("%")[0]).is_global for a in found):
            raise ConnectError("This address is inside a private network and cannot be used.")
    return f"https://{u.hostname}" + (f":{u.port}" if u.port else "")


def _dt(v) -> datetime:
    return datetime.strptime(str(v)[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone(CAIRO).replace(tzinfo=None)


def _rid(v) -> int | None:
    return v[0] if isinstance(v, (list, tuple)) and v else None


class Odoo:
    def __init__(self, url: str, database: str, login: str, key: str, api: str = "", transport: httpx.BaseTransport | None = None):
        self.url, self.db, self.login, self.key, self.api = odoo_url(url), database.strip(), login.strip(), key.strip(), api
        self.http = httpx.Client(timeout=60, transport=transport, follow_redirects=False)
        self.uid: int | None = None

    # ---- calls ----
    def _post(self, path: str, **kw) -> httpx.Response:
        try:
            return self.http.post(self.url + path, **kw)
        except httpx.HTTPError as e:
            raise ConnectError("Your Odoo could not be reached. Check the address, or try again in a few minutes.") from e

    def _xml(self, path: str, method: str, params: tuple):
        r = self._post(path, content=xmlrpc.client.dumps(params, method, allow_none=True).encode(), headers={"Content-Type": "text/xml"})
        if r.status_code >= 400:
            raise ConnectError(f"Odoo answered with an error ({r.status_code}). On Odoo's cloud, connections need the Custom plan.")
        try:
            return xmlrpc.client.loads(r.content, use_builtin_types=True)[0][0]
        except xmlrpc.client.Fault as e:
            raise OdooFault(e.faultString) from e
        except Exception as e:  # noqa: BLE001 - a web page instead of an answer
            raise ConnectError("This address did not answer like an Odoo server. Check it.") from e

    def _json(self, model: str, method: str, body: dict):
        r = self._post(f"/json/2/{model}/{method}", json=body, headers={"Authorization": f"bearer {self.key}", "X-Odoo-Database": self.db})
        if r.status_code in (401, 403) and "AccessError" not in r.text:
            raise ConnectError("Odoo did not accept the API key. Check it, and that your Odoo plan allows connections (Custom plan).")
        if r.status_code >= 400:
            try:
                msg = str(r.json().get("message") or "")
            except ValueError:
                msg = ""
            raise OdooFault(msg or f"error {r.status_code}")
        return r.json()

    def connect(self) -> str:
        if not self.api:
            v = self._xml("/xmlrpc/2/common", "version", ())
            major = int((re.search(r"\d+", str(v.get("server_version", "0"))) or [0])[0])
            self.api = "json2" if major >= 19 else "xmlrpc"
        if self.api == "xmlrpc" and self.uid is None:
            try:
                self.uid = self._xml("/xmlrpc/2/common", "authenticate", (self.db, self.login, self.key, {}))
            except OdooFault as e:
                raise ConnectError("Odoo has no database with this name. Check it.") from e
            if not self.uid:
                raise ConnectError("Odoo did not accept the login email and API key. Check both.")
        return self.api

    def call(self, model: str, method: str, args: list, kw: dict, named: dict):
        """args/kw are for XML-RPC; named is the same call for JSON-2, where every argument has a name."""
        if self.connect() == "json2":
            return self._json(model, method, {**named, **kw})
        return self._xml("/xmlrpc/2/object", "execute_kw", (self.db, self.uid, self.key, model, method, args, kw))

    def read(self, model: str, domain: list, fields: list[str], optional: bool = False) -> list[dict]:
        out, offset = [], 0
        while True:
            try:
                rows = self.call(model, "search_read", [domain], {"fields": fields, "limit": PAGE, "offset": offset, "order": "id"}, {"domain": domain})
            except OdooFault as e:
                if optional:
                    return []                              # that Odoo app is not installed
                raise ConnectError(f"Odoo could not read {model}: {str(e).strip().splitlines()[-1][:200]}") from e
            out += rows
            if len(rows) < PAGE:
                return out
            offset += PAGE

    def check(self) -> dict:
        self.connect()
        n = self.read("res.company", [], ["name", "currency_id"])
        cur = (n[0].get("currency_id") or [0, ""])[1] if n else ""
        if cur != "EGP":
            raise ConnectError(f"This Odoo company works in {cur or 'another currency'}. Decisionai works in Egyptian pounds only for now.")
        return {"name": n[0]["name"], "api": self.api}

    # ---- reading ----
    def fetch(self, since: datetime | None, sales_orders: bool = True) -> Bundle:
        """sales_orders=False when Shopify is connected too: online orders come from Shopify, so they are not counted twice."""
        b = Bundle("Odoo")
        self.check()
        code = self._products(b)
        changed = [["write_date", ">=", since.strftime("%Y-%m-%d %H:%M:%S")]] if since else []
        self._sales(b, code, "pos.order", "pos.order.line", [["state", "in", ["paid", "done", "invoiced"]]] + changed,
                    "qty", "price_subtotal_incl", "Showroom", optional=True)
        if sales_orders:
            self._sales(b, code, "sale.order", "sale.order.line", [["state", "in", ["sale", "done", "cancel"]]] + changed,
                        "product_uom_qty", "price_total", "Website", optional=True)
        else:
            b.notes.append("online_from_shopify")
        return b

    def _products(self, b: Bundle) -> dict[int, str]:
        rows = self.read("product.product", [["sale_ok", "=", True]], ["default_code", "display_name", "name", "categ_id", "standard_price",
                         "lst_price", "qty_available", "incoming_qty", "product_tmpl_id", "product_template_attribute_value_ids"])
        values = {v["id"]: v for v in self.read("product.template.attribute.value", [], ["name", "attribute_id"], optional=True)}
        sup, partners = {}, {}
        for s in self.read("product.supplierinfo", [], ["partner_id", "product_tmpl_id", "product_id", "delay"], optional=True):
            if _rid(s.get("partner_id")):
                sup.setdefault(("p", _rid(s.get("product_id"))) if s.get("product_id") else ("t", _rid(s.get("product_tmpl_id"))), s)
                partners.setdefault(_rid(s["partner_id"]), s)
        code, used = {}, set()
        for r in rows:
            c = str(r.get("default_code") or "").strip().upper()[:40]
            if not c or c in used:
                c = f"OD-{r['id']}"
            used.add(c)
            code[r["id"]] = c
            s = sup.get(("p", r["id"])) or sup.get(("t", _rid(r.get("product_tmpl_id"))))
            kinds = {}
            for vid in r.get("product_template_attribute_value_ids") or []:
                v = values.get(vid)
                if v and v.get("attribute_id"):
                    kinds[option_kind(v["attribute_id"][1])] = v["name"]
            name = re.sub(r"^\[[^\]]*\]\s*", "", r.get("display_name") or r["name"])
            cat = (r.get("categ_id") or [0, ""])[1].split(" / ")[-1]
            b.products.append({"product_id": c, "description": name[:200], "category": "" if cat == "All" else cat[:80],
                               "supplier_id": f"OD-{_rid(s['partner_id'])}" if s else "", "lead": int(s.get("delay") or 7) if s else 0,
                               "cost": float(r.get("standard_price") or 0), "price": float(r.get("lst_price") or 0), "active": True})
            if kinds.get("size") or kinds.get("colour"):
                b.variants.append({"product_id": c, "style": r["name"][:200], "size": (kinds.get("size") or "")[:30],
                                   "colour": (kinds.get("colour") or "")[:40]})
            b.stock[c] = (max(0.0, float(r.get("qty_available") or 0)), max(0.0, float(r.get("incoming_qty") or 0)))
        if partners:
            for p in self.read("res.partner", [["id", "in", list(partners)]], ["name", "city", "phone"]):
                b.suppliers.append({"supplier_id": f"OD-{p['id']}", "supplier_name": (p["name"] or "")[:160], "city": (p.get("city") or "")[:80],
                                    "lead_time_days": int(partners[p["id"]].get("delay") or 7), "phone": str(p.get("phone") or "")[:30]})
        return code

    def _sales(self, b, code, head_model, line_model, domain, qty_field, total_field, channel, optional):
        heads = {h["id"]: h for h in self.read(head_model, domain, ["name", "date_order", "partner_id", "state"], optional=optional)}
        for h in heads.values():
            b.seen_orders.add(h["name"][:60])
        ids = [i for i, h in heads.items() if h["state"] != "cancel"]
        for k in range(0, len(ids), 500):
            for ln in self.read(line_model, [["order_id", "in", ids[k:k + 500]]], ["order_id", "product_id", qty_field, total_field]):
                h, pid, qty = heads.get(_rid(ln["order_id"])), _rid(ln.get("product_id")), round(float(ln.get(qty_field) or 0))
                if h is None or pid not in code or qty == 0:   # a discount, tip or delivery product: not something to restock
                    continue
                total = round(float(ln.get(total_field) or 0), 2)
                b.lines.append({"record_id": h["name"][:60], "original_invoice_id": "", "line_type": "return" if qty < 0 else "sale",
                                "invoice_datetime": _dt(h["date_order"]), "product_id": code[pid], "quantity": qty,
                                "unit_price_egp": round(abs(total / qty), 2), "line_total_egp": total, "governorate": "",
                                "customer_id": str(_rid(h.get("partner_id")) or ""), "payment_method": "", "channel": channel})

    # ---- the only write: a draft purchase order ----
    def draft_order(self, supplier_id: str, lines: list[dict], ref: str) -> str:
        """Creates a request for quotation in Odoo (state: draft). A person confirms it in Odoo."""
        if not re.fullmatch(r"OD-\d+", supplier_id or ""):
            raise ConnectError("This supplier is not from Odoo, so the order cannot be added there.")
        codes = [ln["product_id"] for ln in lines]
        ids = {str(r["default_code"]).strip().upper()[:40]: r["id"] for r in
               self.read("product.product", [["default_code", "!=", False]], ["default_code"])}
        ids |= {c: int(c[3:]) for c in codes if re.fullmatch(r"OD-\d+", c)}
        missing = [c for c in codes if c not in ids]
        if missing:
            raise ConnectError("These products are not in Odoo: " + ", ".join(missing[:5]))
        vals = {"partner_id": int(supplier_id[3:]), "origin": f"Decisionai {ref}", "order_line": [
            [0, 0, {"product_id": ids[ln["product_id"]], "product_qty": ln["qty"], "price_unit": ln["unit_cost_egp"]}] for ln in lines]}
        try:
            made = self.call("purchase.order", "create", [[vals]], {}, {"vals_list": [vals]})
        except OdooFault as e:
            raise ConnectError(f"Odoo did not accept the order: {str(e).strip().splitlines()[-1][:200]}") from e
        oid = made[0] if isinstance(made, list) else made
        got = self.read("purchase.order", [["id", "=", oid]], ["name"])
        return got[0]["name"] if got else str(oid)


class OdooFault(Exception):
    pass
