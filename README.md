# AI Catalogue Preparation Agent

## Store API to ULTY synchronization

The implementation plan in `api_analysis.md` is implemented as a standalone connector in
`src/ulty_integration`. It retrieves products and inventory from the store API, validates products, builds a
durable UUID-to-EAN mapping, transforms records into the ULTY contract, and sends changed products, prices,
and stock to ULTY.

The first release intentionally applies conservative business rules:

- only products with exactly one checksum-valid EAN are synchronized;
- `ACTIVE` products are enabled, `ARCHIVED` products are disabled, and `DRAFT` products are skipped;
- duplicate EANs across products are rejected rather than guessed;
- negative stock is preserved and reported by default, or clamped to zero when configured;
- unchanged product and stock payloads are not sent again;
- technical failures are retried with exponential backoff and produce a non-zero process exit code.

Copy the ULTY section from `.env.example` into `.env`, supply real URLs and credentials, and start with a
validation-only run:

```powershell
$env:ULTY_DRY_RUN="true"
python sync_ulty.py
```

After reviewing the JSON summary and resolving rejected records, enable writes:

```powershell
$env:ULTY_DRY_RUN="false"
python sync_ulty.py
```

The store endpoints may return a JSON array directly or an object whose collection is under `items`, `data`,
or `results`. The ULTY adapter currently uses idempotent `PUT /products/{ean}` and `PUT /stock/{ean}` calls;
both base paths and authentication header names are configurable. If the final ULTY API contract uses batch
or `POST` endpoints, only `src/ulty_integration/adapters.py` needs to change.

Synchronization state is stored in `data/ulty_sync.db`. Run `sync_ulty.py` from a scheduler at the agreed
catalogue/inventory frequency. Each run prints machine-readable totals and issue details suitable for log
collection and alerting. Sales reporting remains excluded because the store sales endpoint, payload, and
idempotency contract have not been supplied.

The store plan's sample EAN `3760123456789` fails the standard EAN-13 checksum. A valid equivalent example is
`3760123456784`; the connector will correctly reject the former.

### ULTY monitoring dashboard

The demonstration dashboard is self-contained. It reads realistic synchronization runs, product mappings,
validation issues, negative-stock transformations, and technical failures directly from
`data/ulty_dashboard_demo.json`. It does not require SQLite, a monitoring API, credentials, or external APIs.

Start the dashboard with one command:

```powershell
streamlit run ulty_dashboard_app.py --server.port 8502
```

Open `http://localhost:8502`.

The dashboard contains read-only views for integration health, latest product and stock totals, product
issues, searchable UUID-to-EAN mappings, negative and unmapped stock, synchronization history and detail,
and technical errors. Edit the bundled JSON fixture to change the presentation data.

Docker users can start the existing applications and the dashboard together:

```powershell
docker compose up --build
```

The dashboard is then available on `http://localhost:8502`.

## ULTY catalogue reliability pipeline

The repository now includes a standalone implementation of the daily product-catalogue reliability plan.
It preserves the existing agent and integration demos while adding a deterministic, auditable pipeline for
the French input schema `id_produit`, `ean`, `nom`, `url_image`, `taxonomie`, and `tva`.

Run the included demonstration catalogue from the command line:

```powershell
python run_catalogue_pipeline.py sample_data/store_listing_produit.csv --output data/output
```

The command creates:

- `clean_catalogue.csv`;
- `quality_report.csv`;
- `human_review_queue.csv`;
- `duplicate_candidates.csv`.

Start the review dashboard with:

```powershell
streamlit run reliability_app.py
```

The implementation includes dataset profiling, critical schema validation, deterministic name/unit/VAT
normalization, EAN checksum checks, image URL syntax checks, configured taxonomy validation, candidate-blocked
duplicate analysis, reusable SQLite mappings, human-review decisions, stage timings, quality metrics, and CSV
exports. Semantic enrichment is exposed as an optional callable in `CataloguePipeline`; it is deliberately
disabled by default so the application remains deterministic and requires no external API key. Network image
availability checks and production scheduling remain production extensions.

### Gemini semantic enrichment

Create a Google AI Studio API key and configure it in `.env`:

```text
GEMINI_API_KEY=your-key
GOOGLE_GEMINI_MODEL=gemini-3.6-flash
GOOGLE_API_TIMEOUT_SECONDS=120
```

Enable Gemini from the reliability dashboard sidebar or pass `--enable-llm` to the CLI:

```powershell
python run_catalogue_pipeline.py sample_data/store_listing_produit.csv --output data/output --enable-llm
```

Only records selected by semantic-candidate rules are sent. Responses use a strict Pydantic schema; EAN
creation is excluded from that schema, taxonomy suggestions must exactly match the local reference file, and
invalid or unavailable responses fall back to human review without interrupting deterministic processing.
Metrics include the model, calls, failures, and input/output token counts. Override the model through
`GOOGLE_GEMINI_MODEL`, the dashboard field, or `--gemini-model`.

A local Streamlit MVP that turns natural-language catalogue instructions into a human-approved, deterministic cleaning workflow.

## What it does

- Imports CSV, XLSX, and XLS catalogues.
- Sends only source headers and at most 10 bounded sample rows to a provider-independent planner.
- Uses Google's hosted Gemma API by default, with OpenAI retained as an optional provider.
- Proposes typed operations for mapping, normalization, size extraction, invalid-price exclusion, duplicate detection, and grouping/sorting.
- Requires approval before executing any proposed operation.
- Executes transformations locally with allowlisted Python/pandas functions; the model cannot run code or modify files.
- Keeps excluded rows visible and editable.
- Requires a second approval before enabling clean CSV, JSON, and audit-report downloads.
- Records automatic changes, user corrections, exclusions, and both approvals in the audit report.

## Setup

Python 3.11 or newer is recommended.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

Create an API key in Google AI Studio and set it in the environment. The default hosted model is `gemma-4-26b-a4b-it`.

```powershell
$env:GEMINI_API_KEY="your-google-ai-studio-key"
$env:CATALOGUE_LLM_PROVIDER="google"
$env:GOOGLE_GEMMA_MODEL="gemma-4-26b-a4b-it"
$env:GOOGLE_API_TIMEOUT_SECONDS="120"
```

Start the application:

```powershell
streamlit run app.py
```

`GOOGLE_API_KEY` is also accepted as an alternative key variable. To use the optional OpenAI adapter, set `CATALOGUE_LLM_PROVIDER=openai`, `OPENAI_API_KEY`, and optionally `OPENAI_MODEL`.

Hosted Gemma generation can take longer than 30 seconds. `GOOGLE_API_TIMEOUT_SECONDS` controls the request deadline and defaults to 120 seconds.

Try `sample_data/messy_catalogue.csv` with:

> Group drinks by size, remove products without prices, and flag duplicates.

## Workflow

1. Upload and preview one catalogue.
2. Enter a natural-language instruction.
3. Review the agent's typed plan and correct its proposed column mapping.
4. Approve the plan, then explicitly execute it.
5. Review and edit every normalized or excluded row.
6. Resolve blocking validation errors.
7. Approve the reviewed result and download the exports.

Required included fields are `product_id`, `name`, `price`, `currency`, and `category`. `size` is optional. Data and history remain in the Streamlit session and are not persisted.

## Tests

Tests use a mocked planner and make no live API calls.

```powershell
pytest -q
```

## MVP limitations

- One file and one Excel sheet are processed at a time.
- No authentication, database, or deployment configuration is included.
- Duplicate detection is deterministic rather than fuzzy.
- The agent supports only the operation allowlist shown in the UI; unsupported requests are reported instead of executed.

## Restaurant–marketplace integration simulator

This repository also contains a separate FastAPI and SQLite demonstration of a restaurant synchronizing
its products with a marketplace and receiving marketplace orders. It does not change the catalogue agent.

Start the API and its Streamlit control panel with Docker:

```powershell
docker compose up --build
```

Then open:

- Integration control panel: http://localhost:8501
- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

The default demonstration keys are `restaurant-demo-key` and `marketplace-demo-key`. Copy `.env.example`
to `.env` and replace them when desired. The SQLite database is stored in the `integration-data` Docker volume.

For native development, install `requirements.txt`, set `INTEGRATION_API_BASE_URL=http://localhost:8000`,
and run these commands in separate terminals:

```powershell
uvicorn src.integration.main:app --reload
streamlit run integration_app.py
```

The REST API is namespaced under `/api/v1`. Restaurant calls use the `X-Restaurant-API-Key` header and
marketplace callbacks use `X-Marketplace-API-Key`. Product synchronization and order delivery are real,
synchronous HTTP calls back to the API, and every request/response exchange is available at
`GET /api/v1/exchanges`.

## Client integration tracking dashboard

The repository also includes a standalone, read-only Streamlit dashboard for monitoring multiple client
marketplace integrations. It shows portfolio metrics, stage progress, active blockers, overdue launches,
and an action history for each client.

Start it with:

```powershell
streamlit run client_dashboard_app.py
```

On first startup, the application creates `data/client_integrations.db` and seeds eight realistic sample
integrations. Seeding is idempotent, so subsequent launches keep the existing database. To use another
database location, set `CLIENT_DASHBOARD_DATABASE_URL` to a SQLAlchemy SQLite URL before startup:

```powershell
$env:CLIENT_DASHBOARD_DATABASE_URL="sqlite:///./data/my_dashboard.db"
streamlit run client_dashboard_app.py
```

Use the sidebar to filter by client, marketplace, responsible person, derived status, or overdue state.
The detail tab shows the four stages, blockers, and action history for the selected integration.

Stage values are `pending`, `in_progress`, `complete`, and `failed`. Progress is the percentage of the four
required stages that are complete. A record is blocked when it has an active blocker or failed stage, and
is live when all four stages are complete. An integration is overdue when its planned go-live date is before
today and its derived status is not `Live`.
