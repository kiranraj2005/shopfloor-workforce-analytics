"""Shopfloor Workforce Pulse: workforce analytics dashboard for a FICTIONAL electric-vehicle plant.

All data is synthetic (see generator/). The dashboard reads the aggregated marts exported to
app/data/ by `python3 -m pipeline.export`, so it needs no database and shows no person-level data.

Run locally:  streamlit run app/app.py
"""
import math
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATA = Path(__file__).parent / "data"
SHOP_ORDER = ["Body", "Paint", "General Assembly", "Battery", "Logistics"]

st.set_page_config(page_title="Shopfloor Workforce Pulse", layout="wide")


@st.cache_data
def _read_csv(path, modified, dates):
    """Cached by file path AND modification time: new data after a push is picked up, not an old cached copy."""
    return pd.read_csv(path, parse_dates=list(dates))


def load(name, dates=()):
    path = DATA / f"{name}.csv"
    return _read_csv(str(path), path.stat().st_mtime, tuple(dates))


weekly = load("weekly_absence", ["week_start"])
by_weekday = load("absence_by_weekday")
by_shop_shift = load("absence_by_shop_shift")
headcount = load("monthly_headcount", ["month_start"])
attrition = load("early_attrition")
time_to_hire = load("time_to_hire")
alerts = load("absence_alerts", ["week_start"])
forecast = load("staffing_forecast", ["origin_week", "target_week"])
evaluation = load("model_evaluation")


def wilson(k, n, z=1.96):
    """95% confidence interval for a share k/n (Wilson method: reliable for small groups)."""
    p = k / n
    d = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return centre - half, centre + half


def ev(component, method, metric):
    row = evaluation[(evaluation.component == component) & (evaluation.method == method)
                     & (evaluation.metric == metric)]
    return float(row.value.iloc[0])


# ------------------------------------------------------------------ header
st.title("Shopfloor Workforce Pulse")
st.caption("Workforce analytics for a **fictional** EV plant: about 3,000 people, 5 shops, 3 shifts, 2025. "
           "All data is synthetic, generated with known patterns and errors so every method can be "
           "checked against the truth. Aggregates only: no individual employee is shown or scored.")

tab_overview, tab_absence, tab_staffing, tab_people, tab_method = st.tabs(
    ["Overview", "Absence & early warning", "Staffing forecast", "Attrition & hiring", "Data quality & methods"])

# ------------------------------------------------------------------ overview
with tab_overview:
    year_end = headcount[headcount.month_start == headcount.month_start.max()]
    absence_rate = weekly.absent.sum() / (weekly.scheduled - weekly.vacation).sum()
    early = attrition.left_within_90_days.sum() / attrition.hires_2025.sum()
    slowest = time_to_hire.sort_values("median_days").iloc[-1]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Headcount, end of 2025", f"{int(year_end.headcount_end.sum()):,}")
    c2.metric("Absence rate 2025", f"{absence_rate:.1%}", help="(sick + unexcused) / (scheduled - vacation)")
    c3.metric("Left within 90 days", f"{early:.1%}", help="Share of Jan-Sep 2025 hires")
    c4.metric("Slowest hiring", f"{slowest.shop}: {slowest.median_days:.0f} days", help="Median days to fill")

    worst = by_shop_shift.sort_values("absence_rate").iloc[-1]
    worst_shift = {"A": "early", "B": "late", "C": "night"}[worst["shift"]]    # worst.shift is a pandas method
    mon = by_weekday.loc[by_weekday.weekday == 1, "absence_rate"].iloc[0]
    mid = by_weekday.loc[by_weekday.weekday.isin([2, 3, 4]), "absence_rate"].mean()
    short = forecast.drop_duplicates(["target_week", "shop"])
    short = short[short.actual < short.required]
    months = sorted(short.target_week.dt.strftime("%B").unique(), key=lambda m: pd.to_datetime(m, format="%B").month)

    st.subheader("What leadership should know")
    st.markdown(f"""
1. **Summer vacation, not sickness, drives understaffing.** All {len(short)} understaffed shop-weeks fall in
   {", ".join(months)}. Staggering summer leave or capping concurrent vacation per shop would remove most of them.
   The forecast flags these weeks up to 8 weeks ahead.
2. **{worst.shop} {worst_shift} shift has the highest absence
   ({worst.absence_rate:.1%}).** Mondays run at {mon:.1%} vs {mid:.1%} midweek. Worth a look at shift patterns
   and return-to-work talks, together with the works council.
3. **{slowest.shop} takes {slowest.median_days:.0f} days to hire** (median), far slower than the other shops,
   while early attrition is highest in {attrition.sort_values('early_attrition_rate').iloc[-1].shop}.
   Faster hiring helps little if new hires leave in their first 90 days.
""")
    st.info("Synthetic data: the numbers show the method, not a real plant.")

# ------------------------------------------------------------------ absence
with tab_absence:
    left, right = st.columns(2)
    with left:
        st.markdown("**Absence rate by shop and shift**")
        heat = alt.Chart(by_shop_shift).mark_rect().encode(
            x=alt.X("shift:N", title="Shift (A early, B late, C night)"),
            y=alt.Y("shop:N", sort=SHOP_ORDER, title=None),
            color=alt.Color("absence_rate:Q", title="Absence", scale=alt.Scale(scheme="oranges"),
                            legend=alt.Legend(format=".0%")),
            tooltip=["shop", "shift", alt.Tooltip("absence_rate:Q", format=".1%")])
        text = heat.mark_text().encode(text=alt.Text("absence_rate:Q", format=".1%"), color=alt.value("black"))
        st.altair_chart((heat + text).properties(height=260), width="stretch")
    with right:
        st.markdown("**Absence rate by weekday**")
        st.altair_chart(alt.Chart(by_weekday).mark_bar().encode(
            x=alt.X("weekday_name:N", sort=["Mon", "Tue", "Wed", "Thu", "Fri"], title=None),
            y=alt.Y("absence_rate:Q", axis=alt.Axis(format="%"), title="Absence"),
            tooltip=[alt.Tooltip("absence_rate:Q", format=".1%")]).properties(height=260),
            width="stretch")

    st.markdown("**Weekly absence by shop and shift, with early-warning alerts**")
    shop = st.selectbox("Shop", SHOP_ORDER, index=SHOP_ORDER.index(alerts.shop.mode().iloc[0]))
    w = weekly[weekly.shop == shop]
    a = alerts[alerts.shop == shop]
    lines = alt.Chart(w).mark_line().encode(
        x=alt.X("week_start:T", title=None),
        y=alt.Y("absence_rate:Q", axis=alt.Axis(format="%"), title="Absence"),
        color=alt.Color("shift:N", title="Shift"))
    points = alt.Chart(a).mark_point(size=160, filled=True, color="red").encode(
        x="week_start:T", y="absence_rate:Q",
        tooltip=["shift", alt.Tooltip("absence_rate:Q", format=".1%"),
                 alt.Tooltip("expected_rate:Q", format=".1%", title="expected"), "z_score"])
    st.altair_chart((lines + points).properties(height=320), width="stretch")

    st.markdown("**All alerts** (absence far above what is normal for that shop and shift in that week)")
    show = alerts.sort_values("week_start").assign(
        week=lambda d: d.week_start.dt.strftime("%d %b %Y"),
        absence=lambda d: (d.absence_rate * 100).round(1).astype(str) + "%",
        expected=lambda d: (d.expected_rate * 100).round(1).astype(str) + "%")
    st.dataframe(show[["week", "shop", "shift", "absence", "expected", "z_score"]],
                 hide_index=True, width="stretch")

# ------------------------------------------------------------------ staffing
with tab_staffing:
    st.markdown("Forecast of people at work per day = (roster - approved vacation) x (1 - forecast absence). "
                "Pick the week the forecast is made; the chart shows the next 8 weeks against what happened.")
    origins = sorted(forecast.origin_week.unique())
    default = pd.Timestamp("2025-05-12") if pd.Timestamp("2025-05-12") in origins else origins[0]
    origin = st.select_slider("Forecast made in the week of", options=origins, value=default,
                              format_func=lambda d: pd.Timestamp(d).strftime("%d %b %Y"))
    f = forecast[forecast.origin_week == origin]
    shops = st.multiselect("Shops", SHOP_ORDER, default=SHOP_ORDER[:2])
    f = f[f.shop.isin(shops)]
    long = f.melt(id_vars=["target_week", "shop"], value_vars=["actual", "forecast", "required"],
                  var_name="series", value_name="people")
    chart = alt.Chart(long).mark_line(point=True).encode(
        x=alt.X("target_week:T", title=None),
        y=alt.Y("people:Q", title="People at work per day", scale=alt.Scale(zero=False)),
        color=alt.Color("series:N", scale=alt.Scale(domain=["actual", "forecast", "required"],
                                                    range=["#1f77b4", "#ff7f0e", "#d62728"])),
        strokeDash=alt.condition(alt.datum.series == "required", alt.value([4, 4]), alt.value([0])),
        facet=alt.Facet("shop:N", columns=2, title=None)).properties(height=220)
    st.altair_chart(chart, width="stretch")

    flagged = f[f.forecast < f.required]
    if len(flagged):
        st.warning(f"{len(flagged)} shop-weeks forecast below minimum staffing: "
                   + ", ".join(f"{r.shop} {r.target_week:%d %b}" for r in flagged.itertuples()))
    else:
        st.success("No shop is forecast below minimum staffing in these 8 weeks.")
    st.caption("Minimum staffing = 76% of the roster. This is an assumption for the demo; "
               "a real plant would use its own staffing standards per shop and shift.")

# ------------------------------------------------------------------ people
with tab_people:
    left, right = st.columns(2)
    with left:
        st.markdown("**Left within 90 days, by shop** (Jan-Sep 2025 hires)")
        st.altair_chart(alt.Chart(attrition).mark_bar().encode(
            x=alt.X("early_attrition_rate:Q", axis=alt.Axis(format="%"), title="Left within 90 days"),
            y=alt.Y("shop:N", sort="-x", title=None),
            tooltip=["hires_2025", "left_within_90_days",
                     alt.Tooltip("early_attrition_rate:Q", format=".1%")]).properties(height=240),
            width="stretch")
        st.caption("Small groups (around 100 hires per shop) make these rates noisy: "
                   "a difference of a few points can be chance.")
    with right:
        st.markdown("**Days to fill a position, by shop**")
        tth = (time_to_hire.rename(columns={"median_days": "median", "p75_days": "slowest quarter starts at"})
               .melt(id_vars="shop", value_vars=["median", "slowest quarter starts at"],
                     var_name="measure", value_name="days"))
        st.altair_chart(alt.Chart(tth).mark_bar().encode(
            x=alt.X("days:Q", title="Days"), y=alt.Y("shop:N", sort=SHOP_ORDER, title=None),
            color=alt.Color("measure:N", title=None), yOffset="measure:N").properties(height=240),
            width="stretch")

    st.markdown("**Training effectiveness: does onboarding reduce early leaving?**")
    n_without = int(attrition.hires_without_onboarding.sum())
    k_without = int(attrition.left_without_onboarding.sum())
    n_with = int(attrition.hires_2025.sum()) - n_without
    k_with = int(attrition.left_within_90_days.sum()) - k_without
    rows = []
    for label, k, n in [("With onboarding", k_with, n_with), ("Without onboarding", k_without, n_without)]:
        low, high = wilson(k, n)
        rows.append({"group": f"{label} ({n} hires)", "rate": k / n, "low": low, "high": high})
    onb = pd.DataFrame(rows)
    bars = alt.Chart(onb).mark_bar(size=34, opacity=0.8).encode(
        y=alt.Y("group:N", title=None, axis=alt.Axis(labelLimit=300)),
        x=alt.X("rate:Q", axis=alt.Axis(format="%"), title="Left within 90 days (95% interval)"),
        tooltip=["group", alt.Tooltip("rate:Q", format=".1%"),
                 alt.Tooltip("low:Q", format=".1%"), alt.Tooltip("high:Q", format=".1%")])
    whiskers = alt.Chart(onb).mark_rule(color="black", strokeWidth=2).encode(y="group:N", x="low:Q", x2="high:Q")
    st.altair_chart((bars + whiskers).properties(height=150), width="stretch")
    overlap = rows[0]["high"] >= rows[1]["low"]
    st.caption(
        f"{rows[1]['rate']:.1%} of new hires without onboarding left within 90 days, against {rows[0]['rate']:.1%} with it. "
        + ("The intervals overlap, so this data cannot yet show that onboarding makes a difference: only "
           f"{n_without} hires skipped it. Worth tracking over more hiring waves before changing the programme."
           if overlap else "The intervals do not overlap: the difference is unlikely to be chance."))

    st.markdown("**Monthly headcount by shop**")
    st.altair_chart(alt.Chart(headcount).mark_area().encode(
        x=alt.X("month_start:T", title=None), y=alt.Y("headcount_end:Q", stack=True, title="Headcount"),
        color=alt.Color("shop:N", sort=SHOP_ORDER)).properties(height=260), width="stretch")

# ------------------------------------------------------------------ methods
with tab_method:
    st.markdown("Because the data is generated, the truth is known. Every method below is **measured** "
                "against it, not just shown.")
    st.markdown("**Data quality: every planted error found**")
    dq = evaluation[(evaluation.component == "data_quality") & evaluation.metric.isin(["planted", "found"])]
    dq = dq.pivot(index="method", columns="metric", values="value").astype(int).reset_index()
    dq = dq.rename(columns={"method": "error type"})
    st.dataframe(dq[["error type", "planted", "found"]], hide_index=True, width="stretch")

    st.markdown("**Early warning: planted absence spikes found**")
    rows = []
    for m, label in [("naive", "Fixed threshold (absence > 10%)"),
                     ("adjusted", "Compared with what is normal for that shop/shift this week"),
                     ("corrected", "Same, with variation measured from the data (used)")]:
        rows.append({"method": label,
                     "spikes found": f"{ev('early_warning', m, 'spikes_found'):.0f} of "
                                     f"{ev('early_warning', m, 'spikes_planted'):.0f}",
                     "false alarms": int(ev("early_warning", m, "false_alarms"))})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    st.markdown("**Staffing forecast: backtest over 2025, 1-8 weeks ahead**")
    rows = []
    for m, label in [("last_week", "Assume next weeks look like this week"),
                     ("naive", "Vacation plan + this week's absence (used)"),
                     ("trailing8", "Vacation plan + 8-week average absence")]:
        caught = ev("staffing_forecast", m, "understaffed_caught")
        total = ev("staffing_forecast", m, "understaffed_total")
        rows.append({"method": label, "error (people/day/shop)": round(ev("staffing_forecast", m, "mae"), 1),
                     "understaffed weeks caught": f"{caught / total:.0%}",
                     "false alarms": int(ev("staffing_forecast", m, "false_alarms"))})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")

    st.markdown("""
**Privacy by design.** Leadership tables hold aggregates only; a test fails if any of them carries an
employee ID. In Germany the works council has a say in tools that monitor employees, so this kind of
reporting would be agreed with them first.

**Limits.** Synthetic data; one year only, so the forecast cannot learn seasons from earlier years;
the 76% minimum staffing is an assumption.
""")
