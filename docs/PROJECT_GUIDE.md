# SchemaBridge: project guide and interview prep

Read this top to bottom once, then open each file it points to.

## 1. The 30-second pitch

"SchemaBridge automates the slowest part of a system migration: deciding which column in the old database maps to which column in the new one. You upload a sample of both tables. My model scores every possible column pair using 32 signals about the names, the values, the formats and the statistics. An assignment algorithm picks the best one-to-one mapping. The system then infers the transformations, generates SQL and data-quality tests, and runs them on the sample in a sandboxed DuckDB, so you only export SQL that is proven to run. Around it there's a secure web app: Argon2 passwords, CSRF protection, encrypted uploads, an audit log and retention. It ships in Docker with CI."

## 2. Request flow (what happens on "use sample data" or an upload)

1. `POST /api/jobs` (`routers/jobs.py`) checks the session cookie and CSRF header, then applies the rate limit.
2. `services/csvio.py` validates the file (CSV text only, ≤ 5 MB, header row, ≤ 150 columns), detects the delimiter and encoding, and reads at most 5,000 rows.
3. `services/pipeline.py`:
   - encrypts each file (`security.encrypt_blob`) and stores only ciphertext in `datasets`
   - profiles every column (`ml/profiling.py`)
   - runs the matcher (`ml/matcher.py`)
   - infers a transform for each proposed pair (`services/transforms.py`)
   - saves `matches` rows with score, status, evidence and SQL
4. The review screen calls `PATCH /api/jobs/{id}/matches/{mid}` for accept, skip and remap. Each decision is audited.
5. `POST /validate` decrypts the source sample and runs `sqlgen.validate`: an in-memory DuckDB with external access off. It previews each column expression, runs the full INSERT, then runs the quality tests.
6. `GET /export/{sql|dbt|json}` works only when no column is pending and validation passed.

## 3. The model, in depth

**Profiling** (`ml/profiling.py`). Each column becomes a fingerprint:
- the inferred type (integer, decimal, date, timestamp, boolean, text)
- null rate, unique ratio, mean and spread of value length
- the share of values matching 17 regex patterns (email, phone, 6 date formats, money, postal code, id code, uuid…)
- numeric range, character mix, upper/lower case ratios, padding
- the most common values

The name is split (`CustName` → `cust name`), abbreviations are expanded (`cust` → `customer`), and synonyms map to shared concepts (`phone`, `telephone`, `mobile` → one concept).

**Features** (`ml/features.py`). 28 pair features plus 4 rank features:
- **Name:** fuzzy ratio, token-set ratio, partial ratio, Jaro-Winkler, token and concept Jaccard, last-token match, how many name words are known.
- **Type:** exact type match, type-group match, both dates, both numeric.
- **Statistics:** null-rate and uniqueness differences, length differences, distinct-count ratio.
- **Format:** pattern-vector L1 distance and cosine similarity, same dominant pattern, character-mix distance, case difference.
- **Values:** Jaccard and containment of the common values, digit-sequence overlap (catches `C0010196` vs `CUS-10196`), numeric range overlap.
- **Rank features:** how far this pair is from the best name and value score that the same source or target column gets with any other column. Pairs aren't judged in isolation.

**Classifier.** `HistGradientBoostingClassifier` from scikit-learn: gradient-boosted decision trees, `class_weight="balanced"` because only ~9% of pairs are true matches.
- *Why trees:* the features are on different scales and interact (a perfect name match matters less when the types disagree). Trees handle that with no scaling, train in seconds on a CPU, and stay explainable.

**Assignment** (`matcher.assign`). The Hungarian algorithm (my own numpy implementation in `ml/treemodel.py`, checked against `scipy.optimize.linear_sum_assignment` on 300 random matrices) on cost `−log(p)`. It maximises the product of the chosen probabilities, which guarantees one-to-one matches. Pairs below the threshold (0.40, chosen by F1 on a validation split) become "no match". Scores ≥ 0.85 are labelled "confident". A person still has to accept every match.

**Training data** (`ml/generator.py`). 8 business domains and 55 column concepts.
- **Target side:** modern names (`date_of_birth`).
- **Source side:** legacy names (`BIRTH_DT`, `DOB`), random prefixes, ~7% cryptic names (`FLD_017`), different formats (YYYYMMDD vs ISO dates, `Y/N` vs `true/false`, `$1,234.50` vs `1234.50`, codes vs labels), and junk columns (`FILLER`, `CHK_SUM`).
- **Variety:** row counts vary (40–400), and the two sides share entities only 55% of the time, so the model can't count on overlapping values.

**Evaluation** (`ml/train.py`). Two whole domains (logistics, support) are held out and never seen in training. Results: F1 98.9% vs 81.5% for a name-only baseline. The gap is the value of reading the data.
- *Be honest about this:* the data is synthetic and the domains share concepts, so real-world accuracy will be lower.

**An overfitting bug I found and fixed (great interview story).** The first version always generated tables with exactly 120 rows. The model learned that "distinct-count ratio ≈ 1" means a match. On my hand-made demo (180 vs 150 rows) it marked `email` → `email` as weak. I randomised row counts and value overlap, retrained, and the demo became correct. Lesson: synthetic generators leak artefacts, so always test on data the generator did not make.

## 4. Transforms (`services/transforms.py`)

Each rule returns a DuckDB SQL expression over the raw text column `v = NULLIF(TRIM(col), '')`:

| Situation | Generated SQL idea |
|---|---|
| `19951205` → date | `CAST(strptime(v, '%Y%m%d') AS DATE)` |
| `01/06/2024` → timestamp | m/d vs d/m detected from the data (any first part > 12 means d/m) |
| `Y`/`N` → boolean | `CASE WHEN lower(v) IN ('y','yes','true','t','1') THEN TRUE …` |
| `$25,000.00` → decimal | strip symbols and commas, then cast |
| `(780) 774-0649` → `+1 780-774-0649` | learns the target "template" and the missing prefix digits, rebuilds with `substr` |
| `C0010196` → `CUS-10196` | learns the target prefix and width, uses `lpad` |
| `M` → `male` | prefix mapping; otherwise frequency-rank mapping flagged "please verify" |
| `RICARDO HUNTER` → `Ricardo Hunter` | title-case with a DuckDB lambda |

All literals go through `ql()` and all identifiers through `qi()`, so user data can't inject SQL.

## 5. Security (be ready to explain each line)

- **Argon2id** (memory-hard, so GPU cracking is expensive). There's a dummy-hash check for unknown emails, so response time doesn't reveal which emails exist.
- **Sessions:** a 256-bit random token in an `HttpOnly; Secure; SameSite=Strict` cookie. The DB stores only its SHA-256 hash, so a DB leak ≠ stolen sessions. Sessions expire after 8 h, and "log out everywhere" is available.
- **CSRF:**
  - a synchronizer token per session, sent in the `X-CSRF-Token` header and compared in constant time;
  - an Origin/Referer check in middleware;
  - SameSite=Strict on top.
- **Brute force:** per-IP sliding-window rate limits, plus account lock-out after 5 failures for 15 min.
- **Envelope encryption:**
  - every upload gets a random AES-256-GCM data key;
  - that key is encrypted with a master key derived from `SB_MASTER_KEY` (environment, never in the DB);
  - the dataset id is bound as AAD, so ciphertext can't be swapped between rows;
  - GCM also detects tampering.
- **Access control:** every job lookup checks `job.user_id == session.user_id`. Other users' jobs return 404, not 403, so their existence isn't revealed.
- **Headers:** a strict CSP (no inline scripts, no third-party origins), `frame-ancestors 'none'`, nosniff, Referrer-Policy, Permissions-Policy, COOP/CORP, and HSTS in production.
- **Sandboxing:** DuckDB runs in memory with `enable_external_access = false`, so generated SQL can't read files or the network.
- **Privacy:** only column statistics are stored in plaintext (no raw values), data is deleted after 30 days, account deletion cascades to everything, and every action is audited.
- **Known trade-offs to mention:**
  - The rate limiter is in-memory (per process). With several instances you'd use Redis.
  - Sign-up says "account exists", which allows email enumeration. A fully private flow would email the user instead.

## 5b. The guest demo (for recruiters)

- **Try the live demo** calls `POST /api/auth/demo`. That creates a guest user with a random password nobody knows (`is_demo = true`), opens a 2-hour session, preloads the sample migration, and starts an 11-step guided tour (`frontend/src/components/Tour.tsx`).
- The tour highlights each part of the screen, explains it, and has "do it for me" buttons that call the same API as a real user would. Nothing is faked.
- The daily retention job deletes guest accounts older than 24 hours, with everything they created. The endpoint uses the sign-up rate limit, so nobody can flood the database.
- If asked why: "A reviewer won't install anything. One click shows the whole system working, and it's still secure."

## 6. Ops (deployment)

- **Vercel:** the FastAPI app runs as one serverless Vercel Function (`index.py` → `backend/app/main.py`) and also serves the built React app. `vercel.json` sets a 60 s limit, keeps dev files out of the bundle, and schedules a daily **Cron Job** that calls `/api/cron/cleanup` (protected by `CRON_SECRET`) to enforce the 30-day retention.
- **Neon Postgres** (from the Vercel Marketplace) stores everything. In serverless mode the app uses no connection pool (`NullPool`), because instances start and stop all the time.
- **Small bundle (great interview point):** training uses scikit-learn, but I export the trees to plain numpy arrays (`ml/treemodel.py`) and wrote my own Hungarian algorithm. So the server needs no scikit-learn, scipy or pandas. That cut the deploy size by about 250 MB, and predictions match scikit-learn exactly (tested to 1e-16).
- **Vercel limits I designed around:** request bodies are capped at 4.5 MB (so uploads are capped at 2 MB each), and the file system is read-only (temp files only in `/tmp`).
- GitHub Actions runs the tests and builds the frontend on every push. A Dockerfile and docker-compose (app + Postgres) are kept for self-hosting.

## 7. Likely interview questions

1. **Why not just use an LLM?** Cost, latency, privacy (the data leaves your servers), and no calibrated probabilities or reproducibility. An LLM could be an extra *feature* for cryptic names, behind the same verifier.
2. **How would you handle 500 tables?** First match tables (aggregate the column-match scores per table pair and run Hungarian at table level), then match columns. Profile tables in parallel, cache profiles.
3. **How do you improve accuracy over time?** Every accept, skip and remap is a labelled example. Store them (anonymised features only), retrain periodically, and compare against a frozen test set before promoting a model.
4. **What if two source columns both look like `phone`?** The assignment is one-to-one, and the rank features push the weaker pair down. The UI shows the alternatives and lets the reviewer remap.
5. **How do you know the SQL is right?** It runs on the sample in DuckDB. Each column expression is checked separately (the error names the column), then the full INSERT, then the tests (not_null, unique ids, accepted values, email pattern).
6. **Scaling the web app?** On Vercel it already scales out automatically (Fluid compute). The only per-instance state is the in-memory rate limiter, so the next step is Redis (Upstash) for rate limits, a queue (Vercel Queues/Celery) for heavy jobs, and Blob storage for large uploads.
7. **What would you add next?** Multi-table matching, an LLM-assisted name feature, active learning from feedback, SSO (OIDC), per-organisation workspaces, and key rotation for the master key (re-wrap the data keys only).

## 8. Demo script (3 minutes)

1. Landing page: show the cursor ring and hover the column strip (the green lens shows the old names).
2. Click **Try the live demo** and follow the guided tour, or sign up (point out the strength meter) and click "use sample legacy CRM".
3. Review screen: open `CUST_ID → customer_id` and show the evidence bars, sample values and the generated `CUS-#####` transform. Then show `CUST_TYP → customer_type`, the "check this" frequency mapping.
4. ⌘K → "accept all confident", skip unmatched, accept the rest with `A`.
5. Validate. Walk through the DuckDB results and quality tests, then export the `.sql`.
6. Show the audit log, the model card and the security page. Finish with "delete account".
