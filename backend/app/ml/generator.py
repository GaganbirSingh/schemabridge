"""Synthetic training data: pairs of (legacy table, modern table) with known answers.

For each pair we know exactly which legacy column maps to which modern column,
so every (source column, target column) combination becomes a labelled example.
The legacy side is made deliberately messy: abbreviations, prefixes, cryptic
names, other date/phone/boolean formats, codes instead of labels, padding.
"""

from __future__ import annotations

import random
import string
import uuid
from dataclasses import dataclass

from faker import Faker

# concept -> (target names, legacy names, value kind)
CONCEPTS: dict[str, tuple[list[str], list[str], str]] = {
    "full_name": (["full_name", "name", "customer_name", "display_name"], ["CUST_NM", "NM", "FULL_NM", "NAME", "CLNT_NAME", "CustName"], "person"),
    "first_name": (["first_name", "given_name"], ["FNAME", "FRST_NM", "F_NAME", "FirstNm"], "first"),
    "last_name": (["last_name", "surname", "family_name"], ["LNAME", "LST_NM", "L_NAME", "SURNM"], "last"),
    "email": (["email", "email_address", "contact_email"], ["EML", "EMAIL_ADDR", "E_MAIL", "MAIL_ID", "EmailAdr"], "email"),
    "phone": (["phone_number", "phone", "telephone"], ["TEL_NO", "PH_NO", "PHONE", "TELNO", "CONTACT_NO"], "phone"),
    "mobile": (["mobile_number", "mobile", "cell_phone"], ["MOB_NO", "CELL", "MBL_NO", "MOBILE"], "phone"),
    "birth_date": (["date_of_birth", "birth_date", "dob"], ["BIRTH_DT", "DOB", "BRTH_DT", "BDAY"], "date_past"),
    "created_at": (["created_at", "created_on", "registered_at"], ["CRT_TS", "CRTD_DT", "CREATE_DATE", "INS_TS", "REG_DT"], "timestamp"),
    "updated_at": (["updated_at", "modified_at", "last_modified"], ["UPD_TS", "MOD_DT", "LAST_UPD", "CHG_TS"], "timestamp"),
    "street": (["address_line_1", "street_address", "street"], ["ADDR_1", "ADDR1", "STR_ADDR", "ADDRESS"], "street"),
    "city": (["city", "town"], ["CITY", "CTY", "CITY_NM", "TOWN"], "city"),
    "state": (["state", "province", "region"], ["ST", "STATE_CD", "PROV", "RGN"], "state"),
    "postal": (["postal_code", "zip_code", "postcode"], ["ZIP", "ZIP_CD", "POST_CD", "PIN_CD"], "postal"),
    "country": (["country", "country_code"], ["CNTRY", "CTRY_CD", "COUNTRY", "NATION"], "country"),
    "company": (["company_name", "company", "organisation"], ["CO_NM", "CMP_NAME", "COMPANY", "ORG"], "company"),
    "customer_id": (["customer_id", "client_id"], ["CUST_ID", "CUST_NO", "CLNT_ID", "CID"], "code_cus"),
    "order_id": (["order_id", "order_number"], ["ORD_ID", "ORD_NO", "ORDER_NUM"], "code_ord"),
    "product_id": (["product_id", "sku", "product_code"], ["PROD_CD", "SKU", "ITM_NO", "PRD_ID"], "code_sku"),
    "product_name": (["product_name", "item_name", "title"], ["PROD_NM", "ITM_DESC", "PRD_NAME", "ARTICLE"], "product"),
    "category": (["category", "product_category"], ["CAT", "CATG", "PROD_CAT", "GRP"], "category"),
    "description": (["description", "notes", "details"], ["DESC", "RMKS", "NOTES", "COMMENTS", "DSCR"], "sentence"),
    "amount": (["total_amount", "amount", "order_total"], ["TOT_AMT", "AMT", "ORD_TOT", "NET_VAL"], "money"),
    "unit_price": (["unit_price", "price"], ["UNIT_PRC", "PRC", "PRICE", "U_PRICE"], "price"),
    "tax": (["tax_amount", "tax", "vat"], ["TAX_AMT", "TAX", "VAT_AMT"], "small_money"),
    "quantity": (["quantity", "qty", "units"], ["QTY", "QNTY", "ORD_QTY", "UNITS"], "quantity"),
    "currency": (["currency", "currency_code"], ["CUR", "CCY", "CURR_CD"], "currency"),
    "status": (["status", "order_status"], ["STAT", "STS", "STATUS_CD", "ORD_STAT"], "status"),
    "is_active": (["is_active", "active", "enabled"], ["ACT_FLG", "ACTIVE_IND", "IS_ACT", "ENBL_FLG"], "boolean"),
    "gender": (["gender", "sex"], ["GNDR", "SEX", "GENDER_CD"], "gender"),
    "employee_id": (["employee_id", "staff_id"], ["EMP_ID", "EMP_NO", "STAFF_NO"], "code_emp"),
    "job_title": (["job_title", "position", "role"], ["JOB_TTL", "POSN", "DESIG", "ROLE"], "job"),
    "department": (["department", "team", "division"], ["DEPT", "DEPT_NM", "DIV", "UNIT"], "department"),
    "salary": (["annual_salary", "salary", "base_pay"], ["SAL", "SLRY", "ANN_SAL", "BASIC_PAY"], "salary"),
    "hire_date": (["hire_date", "start_date", "joined_on"], ["HIRE_DT", "DOJ", "JOIN_DT", "STRT_DT"], "date_recent"),
    "manager_id": (["manager_id", "reports_to"], ["MGR_ID", "MGR_NO", "SUPV_ID"], "code_emp"),
    "invoice_id": (["invoice_id", "invoice_number"], ["INV_NO", "INVC_ID", "BILL_NO"], "code_inv"),
    "due_date": (["due_date", "payment_due"], ["DUE_DT", "PMT_DUE", "PAY_BY"], "date_future"),
    "paid_at": (["paid_at", "payment_date"], ["PAID_DT", "PMT_DT", "SETL_DT"], "date_recent"),
    "payment_method": (["payment_method", "pay_method"], ["PMT_MTHD", "PAY_TYP", "PAY_MODE"], "paymethod"),
    "ticket_id": (["ticket_id", "case_id"], ["TKT_NO", "CASE_NO", "INC_ID"], "code_tkt"),
    "subject": (["subject", "issue_title"], ["SUBJ", "TTL", "ISSUE"], "sentence_short"),
    "priority": (["priority", "severity"], ["PRIO", "PRTY", "SEV"], "priority"),
    "rating": (["rating", "satisfaction_score"], ["RTG", "CSAT", "SCORE"], "rating"),
    "warehouse": (["warehouse_code", "warehouse"], ["WH_CD", "WHS", "DEPOT"], "warehouse"),
    "stock": (["stock_on_hand", "stock_level", "inventory"], ["STK_QTY", "ON_HAND", "INV_QTY"], "stock"),
    "weight": (["weight_kg", "weight"], ["WT", "WGT_KG", "GROSS_WT"], "weight"),
    "tracking": (["tracking_number", "tracking_id"], ["TRK_NO", "AWB_NO", "CONSIGN_NO"], "tracking"),
    "carrier": (["carrier", "shipping_carrier"], ["CARR", "SHP_CARR", "COURIER"], "carrier"),
    "ship_date": (["shipped_at", "ship_date"], ["SHP_DT", "DISP_DT", "SHIP_DATE"], "date_recent"),
    "website": (["website", "homepage_url"], ["WEB", "URL", "WEBSITE_ADDR"], "url"),
    "account_balance": (["account_balance", "balance"], ["ACCT_BAL", "BAL", "CUR_BAL"], "money"),
    "uuid": (["external_ref", "public_id"], ["EXT_REF", "GUID", "EXT_ID"], "uuid"),
    "latitude": (["latitude", "lat"], ["LAT", "GEO_LAT", "Y_COORD"], "lat"),
    "longitude": (["longitude", "lng"], ["LON", "GEO_LNG", "X_COORD"], "lng"),
    "discount": (["discount_percent", "discount"], ["DISC_PCT", "DSCNT", "DISC"], "percent"),
}

DOMAINS: dict[str, list[str]] = {
    "customers": ["customer_id", "full_name", "first_name", "last_name", "email", "phone", "mobile", "birth_date",
                  "gender", "street", "city", "state", "postal", "country", "created_at", "updated_at", "is_active",
                  "company", "uuid", "account_balance"],
    "orders": ["order_id", "customer_id", "created_at", "status", "amount", "tax", "currency", "quantity",
               "payment_method", "ship_date", "discount", "description", "updated_at", "product_id"],
    "products": ["product_id", "product_name", "category", "unit_price", "currency", "weight", "is_active",
                 "description", "created_at", "stock", "rating", "website"],
    "employees": ["employee_id", "first_name", "last_name", "email", "phone", "job_title", "department", "salary",
                  "hire_date", "manager_id", "birth_date", "gender", "is_active", "city", "country"],
    "finance": ["invoice_id", "customer_id", "amount", "tax", "currency", "due_date", "paid_at", "payment_method",
                "status", "description", "created_at", "account_balance", "discount"],
    "support": ["ticket_id", "customer_id", "subject", "description", "priority", "status", "created_at",
                "updated_at", "rating", "email", "employee_id"],
    "inventory": ["product_id", "warehouse", "stock", "unit_price", "weight", "updated_at", "category",
                  "product_name", "city", "latitude", "longitude"],
    "logistics": ["tracking", "order_id", "carrier", "ship_date", "weight", "street", "city", "postal", "country",
                  "status", "phone", "latitude", "longitude"],
}

STATUS = ["pending", "processing", "shipped", "delivered", "cancelled"]
PRIORITY = ["low", "medium", "high", "urgent"]
CATEGORY = ["electronics", "home", "apparel", "sports", "books", "beauty", "toys"]
PAYMETHOD = ["card", "bank_transfer", "cash", "wallet", "upi"]
CARRIERS = ["DHL", "FedEx", "UPS", "BlueDart", "Aramex", "DPD"]
DEPTS = ["Engineering", "Sales", "Finance", "Operations", "Support", "Marketing", "HR"]
COUNTRIES = [("India", "IN"), ("United States", "US"), ("Germany", "DE"), ("United Kingdom", "GB"),
             ("Singapore", "SG"), ("France", "FR"), ("Canada", "CA"), ("Australia", "AU")]
WAREHOUSES = ["WH-DEL-01", "WH-BOM-02", "WH-BLR-03", "WH-SIN-01", "WH-FRA-02"]


@dataclass
class TablePair:
    domain: str
    source: dict[str, list[str]]
    target: dict[str, list[str]]
    truth: dict[str, str]  # source column -> target column


def _canonical(kind: str, f: Faker, r: random.Random):
    """A value in a neutral internal form; formatting happens per side."""
    if kind == "person":
        return f.name()
    if kind == "first":
        return f.first_name()
    if kind == "last":
        return f.last_name()
    if kind == "email":
        return f.email()
    if kind == "phone":
        return "".join(r.choice(string.digits) for _ in range(10))
    if kind in ("date_past", "date_recent", "date_future", "timestamp"):
        if kind == "date_past":
            return f.date_of_birth(minimum_age=18, maximum_age=80)
        if kind == "date_future":
            return f.date_between(start_date="today", end_date="+120d")
        if kind == "timestamp":
            return f.date_time_between(start_date="-4y", end_date="now")
        return f.date_between(start_date="-6y", end_date="today")
    if kind == "street":
        return f.street_address()
    if kind == "city":
        return f.city()
    if kind == "state":
        return f.state_abbr() if r.random() < 0.5 else f.state()
    if kind == "postal":
        return f.postcode()
    if kind == "country":
        return r.choice(COUNTRIES)
    if kind == "company":
        return f.company()
    if kind.startswith("code_"):
        return r.randint(1, 99999)
    if kind == "product":
        return f"{f.color_name()} {r.choice(['Desk Lamp', 'Backpack', 'Headphones', 'Kettle', 'Sneakers', 'Notebook', 'Monitor', 'Chair', 'Jacket', 'Speaker'])}"
    if kind == "category":
        return r.choice(CATEGORY)
    if kind == "sentence":
        return f.sentence(nb_words=r.randint(6, 14))
    if kind == "sentence_short":
        return f.sentence(nb_words=r.randint(3, 6)).rstrip(".")
    if kind == "money":
        return round(r.uniform(5, 5000), 2)
    if kind == "price":
        return round(r.uniform(1, 900), 2)
    if kind == "small_money":
        return round(r.uniform(0.5, 300), 2)
    if kind == "quantity":
        return r.randint(1, 40)
    if kind == "stock":
        return r.randint(0, 5000)
    if kind == "currency":
        return r.choice(["USD", "EUR", "INR", "GBP", "SGD"])
    if kind == "status":
        return r.choice(STATUS)
    if kind == "priority":
        return r.choice(PRIORITY)
    if kind == "boolean":
        return r.random() < 0.7
    if kind == "gender":
        return r.choice(["male", "female", "other"])
    if kind == "job":
        return f.job()
    if kind == "department":
        return r.choice(DEPTS)
    if kind == "salary":
        return r.randint(25, 250) * 1000
    if kind == "paymethod":
        return r.choice(PAYMETHOD)
    if kind == "rating":
        return r.randint(1, 5)
    if kind == "warehouse":
        return r.choice(WAREHOUSES)
    if kind == "weight":
        return round(r.uniform(0.1, 60), 2)
    if kind == "tracking":
        return "".join(r.choice(string.ascii_uppercase + string.digits) for _ in range(12))
    if kind == "carrier":
        return r.choice(CARRIERS)
    if kind == "url":
        return f.url()
    if kind == "uuid":
        return str(uuid.UUID(int=r.getrandbits(128)))
    if kind == "lat":
        return round(r.uniform(-60, 70), 6)
    if kind == "lng":
        return round(r.uniform(-170, 170), 6)
    if kind == "percent":
        return r.choice([0, 5, 10, 12.5, 15, 20, 25])
    return f.word()


PREFIX = {"code_cus": "CUS", "code_ord": "ORD", "code_sku": "SKU", "code_emp": "EMP", "code_inv": "INV", "code_tkt": "TKT"}


def _fmt(kind: str, v, style: int, legacy: bool, r: random.Random) -> str:
    """Format a canonical value. `style` is fixed per column so a column is consistent."""
    if v is None:
        return ""
    if kind == "phone":
        d = v
        opts = [f"+1 {d[:3]}-{d[3:6]}-{d[6:]}", f"({d[:3]}) {d[3:6]}-{d[6:]}", d, f"{d[:3]}.{d[3:6]}.{d[6:]}", f"+91 {d[:5]} {d[5:]}"]
        return opts[style % len(opts)]
    if kind in ("date_past", "date_recent", "date_future"):
        opts = ["%Y-%m-%d", "%Y%m%d", "%m/%d/%Y", "%d.%m.%Y", "%d %b %Y"]
        return v.strftime(opts[0] if not legacy else opts[style % len(opts)])
    if kind == "timestamp":
        opts = ["%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ", "%Y%m%d", "%m/%d/%Y", "%Y-%m-%d"]
        return v.strftime(opts[(style % 2) if not legacy else style % len(opts)])
    if kind == "country":
        name, code = v
        return code if style % 2 else name
    if kind.startswith("code_"):
        if legacy:
            return [str(v), f"{PREFIX[kind]}{v:06d}", f"{v:07d}"][style % 3]
        return [f"{PREFIX[kind]}-{v:05d}", str(v)][style % 2]
    if kind in ("money", "price", "small_money"):
        if legacy:
            return [f"{v:.2f}", f"{v:,.2f}", f"${v:,.2f}", f"{v:.2f} USD"][style % 4]
        return f"{v:.2f}"
    if kind == "boolean":
        opts = [("true", "false"), ("Y", "N"), ("1", "0"), ("yes", "no"), ("T", "F")]
        a, b = opts[0] if not legacy else opts[style % len(opts)]
        return a if v else b
    if kind == "gender":
        if legacy:
            return [v[0].upper(), v.upper(), v.capitalize()][style % 3]
        return v
    if kind in ("status", "priority", "category", "paymethod", "department"):
        s = str(v)
        if legacy:
            options = {"status": STATUS, "priority": PRIORITY, "category": CATEGORY, "paymethod": PAYMETHOD, "department": DEPTS}[kind]
            return [s.upper(), str(options.index(v) + 1), s[:3].upper(), s][style % 4]
        return s.lower()
    if kind == "percent":
        return f"{v}%" if legacy and style % 2 else str(v)
    if kind in ("person", "first", "last", "city", "street", "company", "product"):
        s = str(v)
        if legacy and style % 3 == 0:
            s = s.upper()
        if legacy and style % 4 == 1:
            s = s + "   "
        return s
    if kind == "email" and legacy and style % 3 == 0:
        return str(v).upper()
    return str(v)


def _name_style(name: str, r: random.Random, legacy: bool, prefix: str) -> str:
    if not legacy:
        if r.random() < 0.15:
            parts = name.split("_")
            return parts[0] + "".join(p.capitalize() for p in parts[1:])
        return name
    x = r.random()
    if x < 0.07:
        return r.choice(["FLD_", "COL", "ATTR_", "F"]) + f"{r.randint(1, 60):03d}"
    if x < 0.35 and prefix and not name.startswith(prefix):
        return f"{prefix}_{name}"
    if x < 0.42:
        return name.lower()
    return name


def make_pair(domain: str, f: Faker, r: random.Random) -> TablePair:
    all_concepts = DOMAINS[domain]
    k = r.randint(min(6, len(all_concepts)), len(all_concepts))
    chosen = r.sample(all_concepts, k)
    # target keeps most columns, source keeps most columns; overlap is the truth
    tgt_concepts = [c for c in chosen if r.random() < 0.9]
    src_concepts = [c for c in chosen if r.random() < 0.9 or c in tgt_concepts and r.random() < 0.5]
    pool_size = 500
    shared = r.random() < 0.55
    rows_t, rows_s = r.randint(40, 400), r.randint(40, 400)

    def pool():
        return [{c: (None if r.random() < 0.03 else _canonical(CONCEPTS[c][2], f, r)) for c in chosen} for _ in range(pool_size)]

    p1 = pool()
    p2 = p1 if shared else pool()
    tgt_rows = r.sample(p1, rows_t)
    src_rows = r.sample(p2, rows_s)

    prefix = r.choice(["", "", "C", "T", domain[:4].upper()])
    used_t, used_s = set(), set()
    target, source, truth = {}, {}, {}
    tmap: dict[str, str] = {}
    for c in tgt_concepts:
        tnames, _, kind = CONCEPTS[c]
        name = _name_style(r.choice(tnames), r, False, "")
        while name in used_t:
            name += "_2"
        used_t.add(name)
        style = r.randint(0, 9)
        target[name] = [_fmt(kind, row[c], style, False, r) for row in tgt_rows]
        tmap[c] = name
    for c in src_concepts:
        _, lnames, kind = CONCEPTS[c]
        name = _name_style(r.choice(lnames), r, True, prefix)
        while name in used_s:
            name += "_X"
        used_s.add(name)
        style = r.randint(0, 9)
        source[name] = [_fmt(kind, row[c], style, True, r) for row in src_rows]
        if c in tmap:
            truth[name] = tmap[c]
    # junk columns that exist only in legacy systems
    for _ in range(r.randint(0, 2)):
        jn = r.choice(["FILLER", "RSRV_1", "CHK_SUM", "OLD_FLAG", "BATCH_NO", "SRC_SYS"])
        if jn in used_s:
            continue
        used_s.add(jn)
        source[jn] = [r.choice(["", "", "X", "0", "A1"]) if jn != "BATCH_NO" else str(r.randint(1, 30)) for _ in range(rows_s)]
    # shuffle column order
    source = dict(r.sample(list(source.items()), len(source)))
    target = dict(r.sample(list(target.items()), len(target)))
    return TablePair(domain, source, target, truth)



def generate(n_per_domain: int = 40, seed: int = 7, domains: list[str] | None = None) -> list[TablePair]:
    r = random.Random(seed)
    f = Faker(["en_US", "en_GB", "en_IN"])
    Faker.seed(seed)
    out = []
    for d in domains or list(DOMAINS):
        for _ in range(n_per_domain):
            out.append(make_pair(d, f, r))
    return out
