# OneStream Builder

Turns a client's trial balance and mapping Excel files into OneStream XML: dimension metadata,
cube views, a reporting dashboard and security. It also produces a data-validation report.
It is plain Python, so running it costs **no AI tokens**.

## Quick start

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python samples/make_sample.py      # creates samples/sample_client_tb.xlsx
pytest -q                          # should pass
streamlit run app.py               # opens the dashboard in a browser
```

In the dashboard:

1. Upload the client workbook(s).
2. Point each input (TB, account mapping, ...) at the right sheet, header row and columns.
3. Click **Save this client config**, so the next run for that client is one click.
4. Click **Run**, fix any errors in the client's files, and download the zip.

## What goes in

| Input | Required columns | Optional columns |
|---|---|---|
| Trial balance | Entity, Account, Amount | Account Description, Period |
| Account mapping | Source Account, OneStream Account | OneStream Description, Parent, Account Type |
| Account hierarchy (optional) | Member | Description, Parent, Account Type, Weight |
| Entity mapping (optional) | Source Entity, OneStream Entity | Description, Parent, Currency |
| Security (optional) | Group | Description, Users, Read Entities, Write Entities (`;` separated) |

The column names above are only the defaults. Every client can use their own, and you can pick
them in the dashboard or set them in `config/default.json`.

## What comes out (zip)

| File | Contents | Status |
|---|---|---|
| `metadata.xml` | Entity and Account dimensions, parents, weights, account types, currencies, entity security groups | **Format not verified yet** |
| `cube_views.xml` | One report per top account node (YTD for balance sheet, Periodic for P&L) plus `TB_Validation` | Built from the onestream-xml skill template, which round-tripped in 9.3.1 |
| `dashboards.xml` | Frame / header (entity picker) / content (cube views as tabs) | Follows the skill's pattern, not round-trip tested yet |
| `security.xml` | Groups and user membership | **Format not verified yet** |
| `validation_report.xlsx` | Summary, Issues, TieOut, Mapped_TB, Expected, Security_Matrix | |
| `LOAD_ORDER.txt` | What to load, in which order | |

## Data validation

- **Before generating:** the TB balances by entity and period, every TB account and entity is mapped,
  no source account is mapped twice, account types are valid, there are no hierarchy loops, member
  names won't break member filters, and security groups refer to real entities.
- **Tie-out:** source totals vs. mapped totals, per entity and period.
- **After loading:** the `Expected` sheet lists what each account (base and parent) should show.
  Open the `TB_Validation` cube view and compare.
- **XML:** cube views and dashboards go through the same validator as the onestream-xml skill
  (`osbuilder/xml_validator/`).

## Before first client use: verify the two unverified formats

The onestream-xml skill was built from cube view and workspace exports only. To finish the
metadata and security generators:

1. In a **dev** app, extract one small dimension and the security (Application > Tools > Load/Extract > Extract).
2. Compare them with the `metadata.xml` / `security.xml` this tool generates for the sample.
3. Fix the `FORMAT` block at the top of `osbuilder/generators/metadata.py` and `security.py`.
4. Load the generated file into dev, re-extract it, and diff the two (`compare_roundtrip.py` in the skill).

Also confirm parent totals in `TB_Validation` against `Expected` once. The tool uses a simple
weighted roll-up, while OneStream also applies account-type sign logic.

## Project layout

```
app.py                      Streamlit dashboard (the thing people use)
config/default.json         Defaults: dimension names, cube, sheet/column names, rules
osbuilder/
  model.py                  Canonical model (Project, Dimension, Member, TBLine, SecurityGroup)
  ingest.py                 Excel -> model (sheet/column/header-row mapping)
  validation.py             Data checks, tie-outs, expected values, XML checks
  generators/
    metadata.py             "metadata skill"
    cube_views.py           "cube view skill"
    dashboards.py           "dashboards skill"
    security.py             "security skill"
  pipeline.py               run(): ingest -> validate -> generate -> zip
  xml_validator/            Copy of the onestream-xml skill validator
templates/                  XML templates (from the skill)
samples/make_sample.py      Example client file
tests/                      pytest suite
```

## Where Claude fits

End users never call Claude. Claude, with the onestream-xml skill, is the developer tool for
**building and extending** this app: new report layouts, new dimensions (UD1-UD8), new checks,
and fixing formats after a round-trip diff. Each new rule then becomes code that runs free.

## Sharing with the team

Running locally (`streamlit run app.py`) is fine for one person. For the team, ask IT to host it
internally (an internal VM, Azure App Service, or Streamlit in Snowflake). Client TB data then never
leaves Riveron's environment.
