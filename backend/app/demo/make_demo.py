"""Builds the demo CSVs (a legacy CRM export and a modern platform table)."""
import csv, random
from pathlib import Path
from faker import Faker

OUT = Path(__file__).parent
f = Faker("en_US"); Faker.seed(42); r = random.Random(42)
pool = []
for i in range(400):
    d = "".join(r.choice("0123456789") for _ in range(10))
    m = "".join(r.choice("0123456789") for _ in range(10))
    pool.append(dict(id=10000 + i, name=f.name(), email=f.email(), phone=d, mobile=m if r.random() < 0.6 else None,
        dob=f.date_of_birth(minimum_age=18, maximum_age=75), gender=r.choice(["male", "female"]), street=f.street_address(),
        city=f.city(), state=f.state_abbr(), zip=f.zipcode(), country=r.choice(["US", "US", "US", "CA", "GB", "IN"]),
        ctype=r.choices([1, 2, 3], [5, 3, 1])[0], active=r.random() < 0.8,
        created=f.date_time_between(start_date="-5y", end_date="-1y"), updated=f.date_time_between(start_date="-1y", end_date="now"),
        limit=r.choice([500, 1000, 2500, 5000, 10000, 25000]) + 0.0, tier=r.choice(["gold", "silver", "bronze"])))
src = r.sample(pool, 180); tgt = r.sample(pool, 150)
TYPES = {1: "new", 2: "repeat", 3: "corporate"}
with open(OUT / "legacy_crm_customers.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["CUST_ID", "CUST_NM", "EML_ADDR", "TEL_NO", "TEL_NO_2", "BIRTH_DT", "GNDR", "ADDR_1", "CITY_NM", "ST_CD", "ZIP_CD", "CNTRY", "CUST_TYP", "ACT_FLG", "CRT_TS", "LAST_UPD", "CR_LMT", "FILLER_09", "SRC_SYS"])
    for p in src:
        ph = p["phone"]; mb = p["mobile"]
        w.writerow([f"C{p['id']:07d}", p["name"].upper() + ("  " if r.random() < 0.3 else ""), p["email"],
            f"({ph[:3]}) {ph[3:6]}-{ph[6:]}", f"({mb[:3]}) {mb[3:6]}-{mb[6:]}" if mb else "", p["dob"].strftime("%Y%m%d"),
            p["gender"][0].upper(), p["street"].upper(), p["city"].upper(), p["state"], p["zip"], p["country"], p["ctype"],
            "Y" if p["active"] else "N", p["created"].strftime("%m/%d/%Y"), p["updated"].strftime("%Y%m%d"),
            f"${p['limit']:,.2f}", "", "CRMv2"])
with open(OUT / "platform_customers.csv", "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["customer_id", "full_name", "email", "phone_number", "phone_secondary", "date_of_birth", "gender", "address_line_1", "city", "state", "postal_code", "country_code", "customer_type", "is_active", "created_at", "updated_at", "credit_limit", "loyalty_tier"])
    for p in tgt:
        ph = p["phone"]; mb = p["mobile"]
        w.writerow([f"CUS-{p['id']:05d}", p["name"], p["email"].lower(), f"+1 {ph[:3]}-{ph[3:6]}-{ph[6:]}",
            f"+1 {mb[:3]}-{mb[3:6]}-{mb[6:]}" if mb else "", p["dob"].isoformat(), p["gender"], p["street"], p["city"], p["state"], p["zip"],
            p["country"], TYPES[p["ctype"]], "true" if p["active"] else "false", p["created"].strftime("%Y-%m-%d %H:%M:%S"),
            p["updated"].strftime("%Y-%m-%d %H:%M:%S"), f"{p['limit']:.2f}", p["tier"]])
print("ok")
