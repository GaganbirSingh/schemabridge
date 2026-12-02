"""Vocabulary used to read column names.

Legacy systems abbreviate heavily (CUST_NM, TEL_NO, CRT_TS). We expand common
abbreviations to full words and map synonyms to a shared concept, so the model
can compare *meaning* instead of raw spelling.
"""

import re

# abbreviation -> full word
ABBREVIATIONS = {
    "acct": "account", "accnt": "account", "acc": "account",
    "addr": "address", "adr": "address", "add": "address",
    "amt": "amount", "amnt": "amount",
    "bal": "balance",
    "bday": "birth", "brth": "birth", "dob": "birth date",
    "cat": "category", "ctgy": "category", "categ": "category",
    "cd": "code",
    "cnt": "count", "ct": "count",
    "co": "company", "cmp": "company", "comp": "company",
    "cntry": "country", "ctry": "country",
    "crt": "created", "cre": "created", "crtd": "created",
    "cur": "currency", "curr": "currency", "ccy": "currency",
    "cust": "customer", "cst": "customer", "cus": "customer", "clnt": "client",
    "dept": "department", "dpt": "department",
    "desc": "description", "dsc": "description", "descr": "description",
    "dt": "date", "dte": "date",
    "emp": "employee", "empl": "employee",
    "eml": "email", "mail": "email",
    "fname": "first name", "fnm": "first name", "frst": "first",
    "lname": "last name", "lnm": "last name", "lst": "last",
    "flg": "flag", "flag": "flag", "ind": "flag", "is": "flag",
    "gndr": "gender", "sex": "gender",
    "hr": "hour", "hrs": "hours",
    "id": "id", "no": "number", "num": "number", "nbr": "number", "nr": "number",
    "inv": "invoice", "invc": "invoice",
    "itm": "item",
    "lat": "latitude", "lng": "longitude", "lon": "longitude",
    "mgr": "manager", "mngr": "manager",
    "mob": "mobile", "mbl": "mobile", "cell": "mobile",
    "mod": "modified", "upd": "updated", "updt": "updated", "chg": "updated",
    "nm": "name", "nme": "name",
    "ord": "order", "ordr": "order",
    "pct": "percent", "perc": "percent",
    "ph": "phone", "phn": "phone", "tel": "phone", "telno": "phone",
    "pmt": "payment", "pymt": "payment", "pay": "payment",
    "pos": "position", "pstn": "position",
    "prc": "price", "prce": "price",
    "prod": "product", "prd": "product", "sku": "product code",
    "qty": "quantity", "qnty": "quantity",
    "ref": "reference",
    "reg": "region", "rgn": "region",
    "sal": "salary", "slry": "salary",
    "shp": "shipping", "ship": "shipping", "shpg": "shipping",
    "st": "state", "ste": "state",
    "stat": "status", "sts": "status", "stts": "status",
    "str": "street", "strt": "street",
    "sup": "supplier", "supp": "supplier", "vndr": "supplier", "vendor": "supplier",
    "tkt": "ticket", "tix": "ticket",
    "ts": "timestamp", "tstamp": "timestamp", "tm": "time",
    "txn": "transaction", "trx": "transaction", "tran": "transaction",
    "typ": "type", "tp": "type",
    "usr": "user", "uid": "user id",
    "val": "value",
    "wh": "warehouse", "whs": "warehouse",
    "wt": "weight", "wgt": "weight",
    "zip": "postal", "zipcode": "postal", "postcode": "postal", "pin": "postal",
    "yr": "year", "lmt": "limit", "lim": "limit", "cr": "credit", "typ": "type", "mth": "month", "mo": "month",
}

# words that mean the same thing -> shared concept
SYNONYMS = [
    {"phone", "telephone", "mobile", "contact", "cell"},
    {"customer", "client", "account holder", "buyer", "consumer"},
    {"name", "fullname", "title"},
    {"birth", "born", "dob"},
    {"created", "creation", "inserted", "registered", "signup", "joined", "opened"},
    {"updated", "modified", "changed", "edited"},
    {"postal", "zip", "postcode", "pin"},
    {"amount", "total", "sum", "value", "price", "cost", "fee"},
    {"quantity", "count", "units", "qty"},
    {"status", "state", "stage"},
    {"supplier", "vendor", "provider"},
    {"employee", "staff", "worker", "personnel"},
    {"salary", "pay", "wage", "compensation"},
    {"department", "division", "unit", "team"},
    {"description", "details", "notes", "remarks", "comment", "comments"},
    {"email", "mail", "e-mail"},
    {"gender", "sex"},
    {"product", "item", "article", "goods"},
    {"order", "purchase"},
    {"ticket", "case", "issue"},
    {"shipping", "delivery", "shipment", "dispatch"},
    {"city", "town"},
    {"region", "area", "zone", "territory"},
    {"manager", "supervisor", "lead"},
    {"warehouse", "depot", "store", "location"},
    {"currency", "ccy"},
    {"flag", "active", "enabled", "is"},
]

_CONCEPT = {}
for i, group in enumerate(SYNONYMS):
    for w in group:
        _CONCEPT.setdefault(w, f"c{i}")

KNOWN_WORDS = set(_CONCEPT) | {w for v in ABBREVIATIONS.values() for w in v.split()} | {
    "id", "date", "time", "first", "last", "middle", "street", "line", "country", "code",
    "type", "number", "address", "category", "rating", "score", "priority", "weight",
    "discount", "tax", "balance", "invoice", "payment", "method", "reference", "url",
    "website", "year", "month", "day", "hours", "percent", "latitude", "longitude",
    "company", "job", "position", "hire", "due", "closed", "opened", "channel",
    "source", "language", "tier", "segment", "brand", "color", "size", "stock",
    "reorder", "level", "unit", "transaction", "user", "timestamp", "account",
    "carrier", "tracking", "subject", "agent", "resolution", "sku", "barcode",
}

_SPLIT = re.compile(r"[^a-z0-9]+")


def split_name(name: str) -> list[str]:
    """CustomerName / customer_name / CUST-NM -> ['customer', 'name'] style raw tokens."""
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", str(name))
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", s)
    s = s.lower()
    toks = [t for t in _SPLIT.split(s) if t]
    out = []
    for t in toks:
        m = re.match(r"^([a-z]+)(\d+)$", t)
        if m:
            out.append(m.group(1))
            out.append(m.group(2))
        else:
            out.append(t)
    return out


def expand_tokens(tokens: list[str]) -> list[str]:
    out = []
    for t in tokens:
        if t.isdigit():
            out.append(t)
            continue
        full = ABBREVIATIONS.get(t, t)
        out.extend(full.split())
    return out


def concepts(tokens: list[str]) -> set[str]:
    return {_CONCEPT.get(t, t) for t in tokens if not t.isdigit()}


def known_ratio(tokens: list[str]) -> float:
    words = [t for t in tokens if not t.isdigit()]
    if not words:
        return 0.0
    return sum(1 for t in words if t in KNOWN_WORDS) / len(words)
