# Shopfloor Workforce Pulse

Workforce analytics for a **fictional** electric-vehicle plant: about 3,000 people in 5 shops and 3 shifts, one year of
daily attendance, hiring and leavers. It goes from messy source data to cleaned SQL models, an absence early warning,
an 8-week staffing forecast and a dashboard for HR and plant leadership.

**Live dashboard:** https://shopfloor-workforce-pulse.streamlit.app

> **All data is synthetic.** A generator creates it with known patterns and known errors, written to
> `ground_truth.json`. That makes it possible to **measure** whether each step finds what is really there,
> which real HR data never allows.

## Results, measured against the known truth

| Step | Result |
|---|---|
| Data cleaning | All 5 types of planted source errors found exactly: 1,500 duplicates, 900 missing shift codes, 180 records after an employee left, 40 future dates, 30 impossible hours. 717,134 raw records → 715,384 clean, 250 quarantined with a reason |
| Absence early warning | **8 of 8** planted absence spikes found with **0 false alarms**. A fixed 10% threshold also finds all 8, but with 49 false alarms |
| Staffing forecast (1-8 weeks ahead) | Error of **4.5 people per day per shop**, against 27.1 when assuming "next weeks look like this week" (−83%). **94%** of understaffed weeks flagged in advance |

## Vacation capacity planner

The forecast is also used in a small internal tool in [`planner/`](planner/), built with **TypeScript, React
(Next.js), tRPC, Prisma and PostgreSQL**. HR picks a shop and week, enters how many people asked for leave, and the
tool approves or declines based on the remaining capacity, recording every decision. It reads the forecast
tables and owns only its own table. See [planner/README.md](planner/README.md).

![Vacation capacity planner](planner/docs/planner.png)

## Memo for HR and plant leadership

**Findings**

1. **Summer vacation, not sickness, causes understaffing.** All 50 shop-weeks below minimum staffing fall in June to
   August, in every shop. The forecast flags them up to 8 weeks ahead.
2. **Paint night shift has the highest absence (10.5%)**, against 7.0% plant-wide. Absence is highest on Mondays
   (8.8%) and Fridays (8.0%), against about 6.2% midweek.
3. **Battery takes 64 days to fill a position** (median), against 37-47 days in the other shops, and 14.6% of new
   hires leave within 90 days. Paint loses the most new hires early (18.4%).

**Recommended actions**

1. Stagger summer leave, or cap concurrent vacation per shop, using the forecast to check each plan before approval.
2. Review Paint night-shift patterns and return-to-work conversations, together with the works council.
3. Start Battery hiring earlier, and keep tracking onboarding: new hires without onboarding training left within
   90 days more often (18.2% vs 14.0%), but only 99 hires skipped it and the 95% intervals overlap (11.8-26.9% vs
   11.5-17.0%), so the data cannot prove the effect yet.

## How it works

```mermaid
flowchart LR
    G[generator<br/>3 source exports<br/>+ ground truth] --> R[(raw<br/>as delivered)]
    R --> S[(staging<br/>cleaned, errors quarantined)]
    S --> M[(marts<br/>aggregates only)]
    M --> E[early warning]
    M --> F[staffing forecast]
    E --> M
    F --> M
    M --> X[CSV export] --> D[Streamlit dashboard]
    G -. truth .-> C{{reconciliation<br/>and evaluation}}
    S --> C
    E --> C
    F --> C
```

- **Raw, staging, marts.** The raw layer keeps the source exports untouched, errors included, so every number can be
  traced back. Staging repairs what can be repaired (a missing shift code is filled from HR master data) **before**
  removing duplicates. Rows that cannot be trusted go to a quarantine table with a reason, never silently deleted.
  `pipeline/build.py` then reconciles every count against the ground truth and fails if anything is unexplained.
- **Early warning.** For each shop, shift and week, the expected absence is the shop/shift's usual level relative to
  the plant (median of the previous 8 weeks) times the plant-wide rate this week. That way a flu wave raises
  everyone's expectation instead of triggering alerts everywhere. A first version had 7 false alarms: real absence
  varies more than a coin-flip model assumes, because the same people are off repeatedly. The fix measures that extra
  variation from the data itself (factor 1.27), **without using the planted answers**.
- **Staffing forecast.** People at work per day = (roster − approved vacation) × (1 − forecast absence). The roster
  and approved vacation are known weeks ahead, so only absence needs forecasting. Backtested over 2025 using only data
  available at each forecast date. The simplest absence forecast (this week's rate) beat an 8-week average, because
  absence moves with the season.

## Privacy by design

Leadership tables hold **aggregates only**, and a test fails if any of them contains an employee ID. Nothing scores
individuals. In Germany, the works council has co-determination rights over tools that can monitor employees
(§ 87 (1) no. 6 BetrVG), so reporting like this would be agreed with them before use. This is design context, not
legal advice.

## Limits

- Synthetic data: the findings show the method, not a real plant.
- One year of history, so the forecast cannot learn seasons from earlier years. With real multi-year data, a seasonal
  model is the next thing to test.
- Minimum staffing (76% of the roster) is an assumption; a real plant would use its own standards per shop and shift.
- Early attrition rates rest on about 100 hires per shop, so small differences can be chance.

## Run it

Requires Docker and Python 3.13.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
docker compose up -d

python3 -m generator.generate          # synthetic data, fixed seed
python3 -m pipeline.load_raw           # raw layer (COPY, about 1 second)
python3 -m pipeline.build              # staging, marts, reconciliation
python3 -m analysis.early_warning
python3 -m analysis.staffing_forecast
pytest -q                              # 13 tests
python3 -m pipeline.export             # dashboard data
streamlit run app/app.py
```

GitHub Actions runs the whole chain on every push, against a fresh PostgreSQL, and checks that the dashboard data
matches the pipeline output.

## Project structure

```
generator/   synthetic data with planted patterns and errors
sql/         raw, staging and marts layers
pipeline/    loading, building, reconciliation, export
analysis/    early warning and staffing forecast, each with its evaluation
app/         Streamlit dashboard and its exported data
planner/     vacation capacity planner (TypeScript, Next.js, tRPC, Prisma)
tests/       data-quality, method and dashboard tests
```

## Tech stack

Python (pandas, NumPy), PostgreSQL, SQL, Docker Compose, Streamlit, Altair, pytest, GitHub Actions.
Planner: TypeScript, React, Next.js, tRPC, Prisma, Tailwind, Vitest.
