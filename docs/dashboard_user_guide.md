# Dashboard user guide

Use this dashboard to validate, normalize, enrich, review, and export a daily product catalogue.

## Quick start

1. In the sidebar, upload a CSV under **Daily product catalogue**, or select **Load demonstration catalogue**.
2. Optionally enable **Gemini enrichment** for ambiguous names and taxonomy cases.
3. Review the headline metrics and the **Overview** tab.
4. Inspect validation findings, corrections, and duplicate candidates.
5. Resolve products listed under **Human review**.
6. Download the clean catalogue and quality report.

## Required CSV columns

| Column | Description |
|---|---|
| `id_produit` | Unique product identifier |
| `ean` | EAN-8 or EAN-13 barcode |
| `nom` | Product name |
| `url_image` | Product image URL |
| `taxonomie` | Product taxonomy path |
| `tva` | VAT rate |

Comma- and semicolon-separated CSV files are supported. A file missing a required column is rejected before processing.

## Gemini enrichment

Gemini is optional and disabled by default. Enable it from the sidebar when semantic enrichment is required.

Only selected ambiguous records are sent to Gemini. The model cannot return an EAN, and taxonomy suggestions must match the configured taxonomy reference. API credentials are managed in the application environment and should never be entered into catalogue data.

## Headline metrics

- **Products:** total number of processed records.
- **Valid:** records accepted without unresolved issues.
- **With anomalies:** records containing detected problems.
- **Auto-resolved:** records corrected or enriched automatically.
- **Duplicate pairs:** possible duplicate pairs.
- **Human review:** records requiring a user decision.

## Dashboard tabs

### Overview

Shows the status distribution, dataset profile, and processing warnings. Start here to assess overall catalogue quality.

### Catalogue

Shows the processed records and allows filtering by quality status. Important fields include:

- `nom_original` and `taxonomie_originale`: untouched source values;
- `nom_normalise` and `taxonomie_finale`: currently accepted values;
- `nom_suggere` and `taxonomie_suggeree`: Gemini suggestions awaiting a decision;
- `anomaly_types`: detected problems;
- `correction_method`: source of a correction or suggestion;
- `confidence_score`: confidence from 0 to 1;
- `review_required`: whether a human decision is needed.

Use **Download clean catalogue** to export the processed catalogue.

### Validation

Provides the detailed audit report: affected product and field, original and corrected values, anomaly type, method, confidence, and validation status.

### Corrections

Shows before-and-after values for deterministic corrections and Gemini suggestions. Use it to spot-check automatic changes.

### Duplicates

Shows potential duplicate pairs and their similarity scores. `EAN_EXACT` means both products have the same valid EAN. `FUZZY_NAME` means their normalized names are similar within a candidate group. The system does not automatically merge products.

### Human review

For each queued product:

1. Select the product.
2. Compare the original, accepted, and suggested values.
3. Edit the displayed result if necessary.
4. Enter the reviewer name.
5. Choose a decision and select **Save review decision**.

Decisions:

- **ACCEPT:** accept the displayed result and save it for future reference matching;
- **KEEP_ORIGINAL:** retain the original catalogue information;
- **REJECT_SUGGESTION:** reject the proposed enrichment.

### Performance & cost

Shows processing times, Gemini calls and failures, and token counts. Use the token counts with your organization's Gemini pricing tier to estimate cost.

## Quality statuses

| Status | Meaning |
|---|---|
| `VALID` | No correction or review was required. |
| `AUTO_CORRECTED` | Deterministic rules safely corrected the record. |
| `AUTO_ENRICHED` | A high-confidence Gemini result passed validation. |
| `HUMAN_REVIEW` | The record or suggestion requires a decision. |
| `REJECTED` | A low-confidence Gemini suggestion was not applied. |

## Troubleshooting

- **FILE_REJECTED:** verify the CSV encoding, separator, and required columns.
- **Gemini API-key error:** ask the application administrator to configure `GEMINI_API_KEY` and restart the dashboard.
- **Gemini model error:** verify the model shown in the sidebar is available to the configured API account.
- **Gemini request warning:** deterministic processing still completed; review the affected product manually.
- **Unexpected taxonomy:** update the taxonomy reference file or select an existing allowed path.

## Data safeguards

- Source values are preserved in dedicated original-value columns.
- The dashboard does not overwrite the uploaded CSV.
- Gemini cannot generate or modify EAN values.
- Suggestions awaiting review remain separate from accepted values.
- Duplicate candidates are never automatically merged.
- Accepted human decisions are stored for future reference matching.
