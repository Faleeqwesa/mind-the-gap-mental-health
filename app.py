import os
import json
import requests
import pandas as pd
import plotly.express as px
import streamlit as st
from sklearn.linear_model import LinearRegression
from evaluation import score_benchmark_summary

API = os.getenv("RENDER_API_BASE", "https://cdc-mental-health-agent-api.onrender.com").rstrip("/")

def format_value(value, unit):
    suffix = "days" if unit == "Number" else "%"
    return f"{float(value):.1f} {suffix}"


def build_public_health_insights(
    data, unit, missing_by_location, missing_locations, missing_groups,
    records_missing_values,
):
    """Summarize patterns that are directly supported by returned annual estimates."""
    values = data.dropna(subset=["Year", "Value"]).copy() if not data.empty else data.copy()
    insights = {
        "key": "No numeric estimates were returned for this selection.",
        "pattern": "A year-to-year pattern or matched population difference cannot be established.",
        "relevance": "Validate the available source data before using this selection to guide further assessment or planning.",
        "limitation": "",
    }
    if not values.empty:
        values["Year"] = pd.to_numeric(values["Year"], errors="coerce")
        values = values.dropna(subset=["Year", "Value"]).sort_values("Year")
        series_names = values["Compare"].dropna().astype(str).unique().tolist()
        shared_years = set.intersection(*[
            set(group["Year"].astype(int).unique())
            for _, group in values.groupby("Compare", sort=False)
        ]) if len(series_names) > 1 else set()

        if len(series_names) > 1 and shared_years:
            ranked_years = {}
            for year in sorted(shared_years):
                same_year = values[values["Year"].astype(int) == year]
                top = same_year.loc[same_year["Value"].idxmax()]
                bottom = same_year.loc[same_year["Value"].idxmin()]
                ranked_years[year] = (str(top["Compare"]), str(bottom["Compare"]), float(top["Value"]), float(bottom["Value"]))
            latest_year = max(ranked_years)
            high_name, low_name, high_value, low_value = ranked_years[latest_year]
            gap = high_value - low_value
            top_years = sum(row[0] == high_name for row in ranked_years.values())
            if gap > 0.05:
                if len(ranked_years) > 1:
                    insights["key"] = (
                        f"{high_name} had the highest selected estimate in {top_years} of {len(ranked_years)} shared years. "
                        f"In {latest_year}, it was {format_value(high_value, unit)} versus "
                        f"{format_value(low_value, unit)} for {low_name}."
                    )
                    if top_years == len(ranked_years):
                        insights["pattern"] = f"The same comparison group ranked highest across all {len(ranked_years)} shared years; the difference is recurring in this selection."
                        insights["relevance"] = "A recurring population-level difference can help public health teams decide where additional assessment or monitoring may be useful; it does not explain the cause."
                    else:
                        insights["pattern"] = f"The highest-ranked group changed in some shared years ({top_years} of {len(ranked_years)} years ranked {high_name} highest), so the ordering is not fully consistent."
                        insights["relevance"] = "A changing ranking is a reason to validate the estimates and local context before treating one population as a priority."
                else:
                    insights["key"] = (
                        f"In {latest_year}, {high_name} was {format_value(high_value, unit)} and "
                        f"{low_name} was {format_value(low_value, unit)}."
                    )
                    insights["pattern"] = "Only one shared year is available, so this result cannot show whether the difference is persistent."
                    insights["relevance"] = "Treat this as a finding to validate with another surveillance source, not as evidence of an enduring disparity."
            else:
                insights["key"] = f"The selected groups were within {gap:.1f} {('days' if unit == 'Number' else 'percentage points')} in {latest_year}."
                insights["pattern"] = (
                    f"The highest-ranked group changed across {len(ranked_years)} shared years."
                    if top_years < len(ranked_years)
                    else f"{high_name} remained highest across {len(ranked_years)} shared years, with a small observed separation in the latest year."
                )
                insights["relevance"] = "These estimates do not show a clear separation in the latest shared year; they cannot rule out differences outside the selected years or groups."
        elif len(series_names) > 1:
            insights["key"] = "The selected comparison series have no shared year with numeric estimates."
            insights["pattern"] = "A same-year population difference cannot be established from this selection."
            insights["relevance"] = "Align coverage or validate records before interpreting a difference or using the results for planning."
        else:
            trends = []
            for name, group in values.groupby("Compare", sort=False):
                group = group.sort_values("Year").drop_duplicates("Year")
                if len(group) < 2:
                    continue
                changes = group["Value"].astype(float).diff().dropna().tolist()
                net_change = float(group.iloc[-1]["Value"]) - float(group.iloc[0]["Value"])
                if abs(net_change) > 0.05:
                    trends.append((abs(net_change), str(name), group, changes, net_change))
            if trends:
                _, name, group, changes, net_change = max(trends, key=lambda item: item[0])
                first, last = group.iloc[0], group.iloc[-1]
                rising_each_step = all(change > 0.05 for change in changes)
                falling_each_step = all(change < -0.05 for change in changes)
                direction = "rose" if net_change > 0 else "fell"
                insights["key"] = (
                    f"{name} {direction} by {abs(net_change):.1f} {('days' if unit == 'Number' else 'percentage points')} "
                    f"from {int(first['Year'])} to {int(last['Year'])}."
                )
                if rising_each_step or falling_each_step:
                    word = "increased" if rising_each_step else "decreased"
                    insights["pattern"] = f"The estimate {word} at every observed year-to-year step across {len(changes)} intervals."
                    insights["relevance"] = "A consistent direction can support continued monitoring; the estimates alone do not identify causes or predict future values."
                else:
                    low, high = float(group["Value"].min()), float(group["Value"].max())
                    insights["pattern"] = (
                        f"Values fluctuated between {format_value(low, unit)} and {format_value(high, unit)}; "
                        "the endpoint change does not describe every year in between."
                    )
                    insights["relevance"] = "The fluctuation suggests monitoring the next reporting period before interpreting the endpoint as a continuing trend."
            else:
                years = sorted(values["Year"].astype(int).unique())
                if len(years) < 2:
                    insights["key"] = f"Only one year of numeric estimates is available ({years[0]})."
                    insights["pattern"] = "A change over time cannot be assessed from one year."
                    insights["relevance"] = "Validate the estimate and wait for comparable reporting periods before using it to infer a trend."
                else:
                    insights["key"] = "No clear endpoint change was detected across the observed years."
                    insights["pattern"] = f"The selected series spans {years[0]}–{years[-1]}, but its first and last estimates are similar."
                    insights["relevance"] = "A stable endpoint does not rule out changes within the period or differences in other populations."

    limitation_parts = []
    known_year_details = bool(missing_by_location)
    if known_year_details:
        year_gaps = [
            f"{location}: {', '.join(map(str, years_missing))}"
            for location, years_missing in missing_by_location.items() if years_missing
        ]
        if year_gaps:
            limitation_parts.append("missing years (" + "; ".join(year_gaps[:2]) + ")")
    if missing_locations:
        limitation_parts.append("selected locations without matches (" + ", ".join(missing_locations[:2]) + ")")
    if missing_groups:
        limitation_parts.append("selected groups without matches (" + ", ".join(missing_groups[:2]) + ")")
    if records_missing_values is not None and records_missing_values > 0:
        limitation_parts.append(f"{records_missing_values} matched records without numeric estimates")
    if limitation_parts:
        insights["limitation"] = "Interpret with care because this selection includes " + "; ".join(limitation_parts) + ". Missing values are not zero."
    elif not known_year_details and records_missing_values is None:
        insights["limitation"] = "Coverage counts were not returned for every dimension; these population-level estimates do not establish cause or individual need."
    else:
        insights["limitation"] = "No missing coverage was reported for this selection; these population-level estimates remain descriptive and do not establish cause or individual need."
    return insights


def build_recommended_next_steps(
    data, unit, missing_by_location, missing_locations, missing_groups,
    records_missing_values,
):
    """Turn supported patterns and known gaps into concise public-health actions."""
    recommendations = []
    values = data.dropna(subset=["Year", "Value"]).copy() if not data.empty else data.copy()
    if not values.empty:
        values["Year"] = pd.to_numeric(values["Year"], errors="coerce")
        values = values.dropna(subset=["Year", "Value"])
        series_names = values["Compare"].dropna().astype(str).unique().tolist()
        shared_years = set.intersection(*[
            set(group["Year"].astype(int).unique())
            for _, group in values.groupby("Compare", sort=False)
        ]) if len(series_names) > 1 else set()
        value_unit = "days" if unit == "Number" else "percentage points"

        if len(series_names) > 1 and shared_years:
            latest_year = max(shared_years)
            latest = values[values["Year"].astype(int) == latest_year]
            high = latest.loc[latest["Value"].idxmax()]
            low = latest.loc[latest["Value"].idxmin()]
            gap = float(high["Value"]) - float(low["Value"])
            if gap >= 1.0:
                years_top = 0
                for year in shared_years:
                    year_rows = values[values["Year"].astype(int) == year]
                    top = year_rows.loc[year_rows["Value"].idxmax()]
                    years_top += str(top["Compare"]) == str(high["Compare"])
                if len(shared_years) > 1 and years_top == len(shared_years):
                    recommendations.append((
                        "Validate the recurring difference",
                        f"{high['Compare']} ranked highest in {years_top} shared years, with a {gap:.1f} {value_unit} gap in {latest_year}; confirm it against another surveillance source before using it in planning.",
                    ))
                else:
                    recommendations.append((
                        "Validate before planning",
                        f"The {gap:.1f} {value_unit} gap between {high['Compare']} and {low['Compare']} appears in {latest_year}; corroborate it with another credible source before treating it as a persistent disparity.",
                    ))
        elif len(series_names) > 1:
            recommendations.append((
                "Resolve the comparison gap",
                "The selected series have no shared year with numeric values; confirm reporting coverage before drawing conclusions or allocating follow-up.",
            ))

        trend_candidates = []
        for name, group in values.groupby("Compare", sort=False):
            group = group.sort_values("Year").drop_duplicates("Year")
            if len(group) < 2:
                continue
            changes = group["Value"].astype(float).diff().dropna().tolist()
            net_change = float(group.iloc[-1]["Value"]) - float(group.iloc[0]["Value"])
            if abs(net_change) < 0.5:
                continue
            consistent = all(change > 0.05 for change in changes) or all(change < -0.05 for change in changes)
            trend_candidates.append((abs(net_change), str(name), group, net_change, consistent))
        if trend_candidates and len(recommendations) < 3:
            _, name, group, net_change, consistent = max(trend_candidates, key=lambda item: item[0])
            direction = "rose" if net_change > 0 else "fell"
            start_year, end_year = int(group.iloc[0]["Year"]), int(group.iloc[-1]["Year"])
            pattern = "without a year-to-year reversal" if consistent else "between the first and last observed years"
            recommendations.append((
                "Set up a monitoring review",
                f"The estimate for {name} {direction} {abs(net_change):.1f} {value_unit} from {start_year} to {end_year} {pattern}; review the next reporting cycle before changing plans.",
            ))

    coverage_gaps = []
    year_gaps = [
        f"{location}: {', '.join(map(str, years_missing))}"
        for location, years_missing in missing_by_location.items() if years_missing
    ]
    if year_gaps:
        coverage_gaps.append("missing years (" + "; ".join(year_gaps[:2]) + ")")
    if missing_locations:
        coverage_gaps.append("locations without matching records (" + ", ".join(missing_locations[:2]) + ")")
    if missing_groups:
        coverage_gaps.append("groups without matching records (" + ", ".join(missing_groups[:2]) + ")")
    if records_missing_values is not None and records_missing_values > 0:
        coverage_gaps.append(f"{records_missing_values} records without numeric values")
    if coverage_gaps and len(recommendations) < 3:
        recommendations.append((
            "Resolve the coverage gaps",
            "Check reporting notes or coordinate with the data steward about " + "; ".join(coverage_gaps) + " before using these comparisons for planning.",
        ))

    if not recommendations:
        recommendations.append((
            "Validate before acting",
            "This selection does not establish a recurring difference or consistent multi-year change; verify the estimate with a second source before basing follow-up plans on it.",
        ))
    return recommendations[:3]


def render_public_health_insights(insights, ai_explanation):
    st.markdown(f"**Key finding** — {insights['key']}")
    st.markdown(f"**Pattern** — {insights['pattern']}")
    st.markdown(f"**Public health relevance** — {insights['relevance']}")
    st.caption(f"**Data limitation** — {insights['limitation']}")
    with st.expander("View the original AI-generated explanation"):
        explanation = str(ai_explanation or "").strip()
        if explanation:
            st.markdown(explanation)
        else:
            st.info("The API did not return an AI-generated explanation.")




st.set_page_config(page_title="Mind the Gap", page_icon="🧠", layout="wide")
st.title("Mind the Gap")
st.caption("Explore CDC mental health indicators. Select filters, choose what to compare, then view the graph and agent summary.")

@st.cache_data(ttl=1800)
def options():
    r = requests.get(f"{API}/options", timeout=120); r.raise_for_status(); return r.json()

try:
    o = options()
except Exception as e:
    st.error("The data service is unavailable. Refresh in a moment and try again.")
    with st.expander("Technical details"):
        st.caption(type(e).__name__)
    st.stop()

st.subheader("1. Choose the question and values")
q = st.selectbox("CDC question", o["questions"])
u = "Number" if "average mentally unhealthy days" in q.lower() else "%"
st.caption(f"Unit is set automatically to {u} for this question.")
@st.cache_data
def estimate_options(question, unit):
    data = pd.read_csv("data/mental_health_cdi.csv", usecols=["Question", "DataValueUnit", "DataValueType"])
    rows = data[(data["Question"] == question) & (data["DataValueUnit"] == unit)]
    return sorted(rows["DataValueType"].dropna().unique())
st.markdown("""<style>
:root{--primary-color:#4b83af}
.stApp,[data-testid="stAppViewContainer"]{background:radial-gradient(ellipse at 78% 0%,rgba(45,99,141,.20),transparent 38%),#0a1119;color:#e1ebf3}
[data-testid="stHeader"]{background:rgba(10,17,25,.96)}
.block-container{max-width:1200px;padding-top:2.1rem;padding-bottom:3rem}
h1,h2,h3{color:#a9cbea;letter-spacing:-.02em}
h1{font-size:2.7rem!important}h2{font-size:1.7rem!important}
p,label,[data-testid="stWidgetLabel"] p{color:#d6e3ee;line-height:1.55}
[data-testid="stCaptionContainer"] p{color:#9eb4c6}
div[data-baseweb="select"]>div,div[data-baseweb="input"]>div{background:#111e2b!important;border-color:#35536c!important;color:#e4eef6!important;border-radius:9px}
[data-baseweb="tag"],[data-baseweb="tag"]>span{background:#254b6b!important;color:#e5f1fa!important;border-radius:7px}
[data-baseweb="tag"] svg{fill:#cfe4f5!important}
[data-baseweb="slider"] [role="slider"]{background:#78acd4!important;border:2px solid #d2e6f4!important;box-shadow:0 0 0 3px #254b6b!important}
[data-baseweb="slider"] [data-testid="stTickBar"]{background:#345c7b!important}
button[kind="primary"],button[data-testid="baseButton-primary"]{background:linear-gradient(120deg,#285f8a,#377ca9)!important;border:1px solid #6091b6!important;color:#f1f7fb!important;border-radius:10px;padding:.55rem 1rem;transition:background .15s ease}
button[kind="primary"]:hover,button[data-testid="baseButton-primary"]:hover{background:#4287b4!important;border-color:#8ab5d5!important}
div[data-testid="stVerticalBlockBorderWrapper"]{border-color:#29465d!important;border-radius:14px!important;background:linear-gradient(135deg,rgba(30,58,79,.72),rgba(15,27,39,.86))}
[data-testid="stMetric"]{background:#112131;border:1px solid #29465d;border-radius:12px;padding:14px}
[data-testid="stMetricLabel"] p{color:#b8cde0!important}[data-testid="stMetricValue"]{color:#d8ebfa!important}
[data-testid="stDataFrame"]{border:1px solid #29465d;border-radius:10px}
[data-testid="stExpander"]{border:1px solid #29465d!important;border-radius:10px!important;background:#101b27}
div[data-testid="stAlert"]{background:#132a3d!important;border:1px solid #355a77!important;color:#e2eef6!important;border-radius:10px}
div[data-testid="stAlert"] p{color:#e2eef6!important}
:focus-visible{outline:3px solid #8ac2e8!important;outline-offset:2px}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important}}
</style>""",unsafe_allow_html=True)
types = estimate_options(q, u)
if not types:
    st.warning("No estimate types are available for this question and unit.")
    st.stop()
def_type = "Crude Mean" if u == "Number" else "Crude Prevalence"
t = st.selectbox("Estimate type", types, index=types.index(def_type) if def_type in types else 0)
y0, y1 = min(o["years"]), max(o["years"])
years = st.slider("Year range", y0, y1, (y0, y1))

st.subheader("2. Choose what to compare")
cats = [c for c in o["demographic_categories"] if c != "Overall"]
compare_options = ["Location"] + cats
if years[0] == years[1]:
    compare_options.insert(1, "Year")
compare = st.selectbox("Compare by", compare_options, help="Year is available only when the selected year range is a single year.")
allcats = o["demographic_categories"]
defcat = "Overall" if "Overall" in allcats else allcats[0]
locs, dcats, groups = [], [], []
if compare == "Location":
    defaults = [x for x in ["North Carolina", "United States"] if x in o["locations"]]
    locs = st.multiselect("Locations", o["locations"], default=defaults)
    c = st.selectbox("Population filter", allcats, index=allcats.index(defcat))
    dcats = [c]; opts = o["groups_by_category"].get(c, [])
    groups = st.multiselect("Population group", opts, default=["Overall"] if "Overall" in opts else opts[:1])
else:
    defaultloc = "North Carolina" if "North Carolina" in o["locations"] else o["locations"][0]
    locs = [st.selectbox("Location", o["locations"], index=o["locations"].index(defaultloc))]
    c = st.selectbox("Population filter", allcats, index=allcats.index(defcat)) if compare == "Year" else compare
    dcats = [c]; opts = o["groups_by_category"].get(c, [])
    groups = st.multiselect("Groups to compare", opts, default=["Overall"] if compare == "Year" and "Overall" in opts else opts)

st.subheader("Benchmarking check")
run_summary_check = st.checkbox("Review this summary with the 20 evaluation questions")
st.caption("This optional check reuses the existing graph-and-summary response.")

st.subheader("3. Generate results")

current_payload = (
    dict(data_unit=u, question=q, start_year=years[0], end_year=years[1], locations=locs,
         demographic_categories=dcats, demographic_groups=groups, estimate_type=t)
    if locs and groups else None
)

if st.button("Generate graph and Summary", type="primary"):
    if current_payload is None:
        st.warning("Select at least one location and group.")
    else:
        try:
            with st.spinner("Mind the Gap is retrieving and checking CDC Data…"):
                response = requests.post(f"{API}/analyze", json=current_payload, timeout=180)
                response.raise_for_status()
                st.session_state["mindgap_result"] = {
                    "answer": response.json(),
                    "payload": current_payload,
                    "compare": compare,
                }
        except Exception as e:
            st.error("The comparison request failed. The details below identify what needs fixing.")
            if isinstance(e, requests.HTTPError) and e.response is not None:
                try:
                    error_body = e.response.json()
                    detail = error_body.get("detail", error_body)
                except ValueError:
                    detail = e.response.text or "The API returned an unreadable error response."
                st.warning(f"API response ({e.response.status_code}): {detail}")
            else:
                st.warning(f"{type(e).__name__}: {str(e)[:500] or 'No additional error details were provided.'}")
            with st.expander("Technical details"):
                st.caption(f"{type(e).__name__}: {str(e)[:1000]}")

if "mindgap_result" in st.session_state:
    saved = st.session_state["mindgap_result"]
    answer = saved["answer"]
    payload = saved["payload"]
    result_compare = saved["compare"]
    result_unit = payload["data_unit"]
    result_question = payload["question"]
    scope_id = str(abs(hash(json.dumps(payload, sort_keys=True))))
    if current_payload != payload or compare != result_compare:
        st.info("Showing the results from the last generated filters. Select Generate graph and Summary to refresh them.")

    d = pd.DataFrame(answer["analysis"]["summary_by_location_and_year"])
    if not d.empty:
        d["Compare"] = (
            d["YearStart"].astype(str) if result_compare == "Year"
            else d["LocationDesc"] if result_compare == "Location"
            else d["Stratification1"]
        )
        if result_compare in ("Location", "Year") and len(payload["demographic_groups"]) > 1:
            d["Compare"] = d["Compare"].astype(str) + " · " + d["Stratification1"].astype(str)
        d.rename(columns={"YearStart": "Year", "mean_value": "Value", "number_of_records": "Records"}, inplace=True)
        d.reset_index(drop=True, inplace=True)
        d["_PointID"] = range(len(d))

    quality = answer.get("quality", {}) or {}
    missing_by_location = quality.get("missing_years_by_location", {}) or {}
    coverage = answer.get("coverage", {}) or {}
    retrieval = answer.get("retrieval", {}) or {}
    missing_locations = coverage.get("selected_locations_without_matching_records", []) or []
    missing_groups = coverage.get("selected_demographic_groups_without_matching_records", []) or []
    matching_records = coverage.get("matching_records", retrieval.get("matching_rows"))
    records_with_values = coverage.get("records_with_numeric_values", retrieval.get("rows_with_values"))
    records_missing_values = coverage.get("records_missing_numeric_values", retrieval.get("rows_missing_values"))

    if d.empty:
        if retrieval.get("matching_rows", 0):
            st.warning("Matching CDC records were found, but none contain numeric values to graph.")
        else:
            st.warning("No CDC rows match these filters. Please edit the filters and try again.")
    else:
        st.markdown("### 1. Results graph")
        x = "Compare" if result_compare == "Year" else "Year"
        color = None if result_compare == "Year" else "Compare"
        fig = px.bar(
            d, x=x, y="Value", color=color,
            color_discrete_sequence=px.colors.sequential.Blues[2:],
            barmode="group", text_auto=".1f", hover_data=["Records"],
            title=f"{result_question} — compared by {result_compare}"
        )
        fig.update_layout(
            paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="#0b121a",
            font_color="#d9e6f1", xaxis_gridcolor="#24384a",
            yaxis_gridcolor="#24384a", title_font_size=18,
            legend_title_text="Comparison group", margin=dict(l=16,r=16,t=58,b=20)
        )
        fig.update_yaxes(title_text="Days" if result_unit == "Number" else "Percent (%)", rangemode="tozero")
        fig.update_xaxes(title_text="Year" if result_compare != "Year" else "Selected year")
        st.plotly_chart(fig, use_container_width=True, key=f"comparison_chart_{scope_id}")
        point_labels = {}
        for _, row in d.iterrows():
            label = (
                f"{int(row['Year'])} · {row['LocationDesc']} · "
                f"{row['StratificationCategory1']}: {row['Stratification1']} · "
                f"{format_value(row['Value'], result_unit)}"
            )
            if label in point_labels:
                label += f" · {row['Compare']}"
            point_labels[label] = int(row["_PointID"])
        selected_label = st.selectbox(
            "Inspect a data point",
            ["Choose an estimate"] + list(point_labels),
            key=f"inspect_point_{scope_id}",
            help="Choose an estimate to see its record count and comparison with the previous observed year.",
        )
        selected_row = d.loc[point_labels[selected_label]] if selected_label in point_labels else None
        if selected_row is not None:
            st.markdown(
                f"**Selected estimate:** {int(selected_row['Year'])} · "
                f"{selected_row['LocationDesc']} · {selected_row['StratificationCategory1']}: "
                f"{selected_row['Stratification1']} — {format_value(selected_row['Value'], result_unit)}"
            )
            if pd.notna(selected_row.get("Records")):
                st.caption(f"{int(selected_row['Records']):,} CDC records contributed to this estimate.")
            previous = d[
                (d["Compare"].astype(str) == str(selected_row["Compare"]))
                & (pd.to_numeric(d["Year"], errors="coerce") < int(selected_row["Year"]))
            ].sort_values("Year")
            if not previous.empty:
                prior = previous.iloc[-1]
                change = float(selected_row["Value"]) - float(prior["Value"])
                unit_name = "days" if result_unit == "Number" else "percentage points"
                direction = "higher" if change > 0 else "lower" if change < 0 else "unchanged"
                st.caption(
                    f"{abs(change):.1f} {unit_name} {direction} than the previous observed estimate "
                    f"({int(prior['Year'])}); this difference does not establish a cause."
                )

    st.markdown("### 2. Public Health Insights")
    insights = build_public_health_insights(
        d, result_unit, missing_by_location, missing_locations, missing_groups, records_missing_values
    )
    render_public_health_insights(insights, answer.get("explanation", ""))

    st.markdown("### 3. Data coverage")
    observed_by_location = quality.get("years_by_location", {}) or {}
    if missing_by_location:
        coverage_columns = st.columns(min(3, len(missing_by_location)))
        for i, location in enumerate(missing_by_location):
            with coverage_columns[i % len(coverage_columns)]:
                with st.container(border=True):
                    st.markdown(f"**{location}**")
                    missing_years = sorted(missing_by_location.get(location) or [])
                    if missing_years:
                        st.warning("Missing years: " + ", ".join(map(str, missing_years)))
                    else:
                        st.success("No missing years in the selected period.")
                    observed_years = sorted(observed_by_location.get(location) or [])
                    if observed_years:
                        st.caption("Years with records: " + ", ".join(map(str, observed_years)))
    else:
        st.info("The service did not return year-coverage details for this selection.")

    if matching_records is not None:
        coverage_columns = st.columns(3)
        coverage_columns[0].metric("Matching CDC records", matching_records)
        coverage_columns[1].metric("Records with numeric values", records_with_values if records_with_values is not None else "—")
        coverage_columns[2].metric("Records missing numeric values", records_missing_values if records_missing_values is not None else "—")

    if missing_locations:
        st.warning("Selected locations with no matching records for these filters: " + ", ".join(missing_locations))
    if missing_groups:
        st.warning("Selected demographic groups with no matching records: " + ", ".join(missing_groups))

    observed_groups = coverage.get("observed_demographic_groups_by_category", {}) or {}
    group_inventory = [
        f"{category}: {', '.join(observed)}"
        for category, observed in observed_groups.items() if observed
    ]
    if group_inventory:
        st.caption(
            "Demographic groups observed in this selected data scope: "
            + "; ".join(group_inventory)
            + ". This is an inventory of observed groups; it does not imply that every group should have a record in every location or year."
        )

    st.markdown("### Recommended Next Steps")
    recommendations = build_recommended_next_steps(
        d, result_unit, missing_by_location, missing_locations, missing_groups, records_missing_values
    )
    for title, sentence in recommendations:
        st.markdown(f"- **{title}:** {sentence}")

    if run_summary_check:
        checks = score_benchmark_summary(payload, answer, answer.get("explanation", ""))
        passed = sum(item["pass"] for item in checks)
        st.markdown("Benchmarking check")
        st.info(f"This summary met **{passed} of 20 evaluation criteria**. Review each result below.")
        with st.expander("Review all 20 questions"):
            review = pd.DataFrame(checks)[["id", "question", "pass", "agent_answer", "expected_answer", "scoring_rule", "why"]].copy()
            review["expected_answer"] = review["expected_answer"].map(lambda value: json.dumps(value, ensure_ascii=False))
            st.dataframe(review, use_container_width=True, hide_index=True)

    st.markdown("### 4. Linear trend analysis")
    st.caption("A scikit-learn linear regression is fitted separately for each comparison group: year is the input and annual mean value is the outcome. Positive and negative slopes describe upward and downward historical change; this is not a future prediction.")
    if d.empty:
        st.info("A linear trend is unavailable because no numeric annual values were returned.")
    else:
        slopes = {}
        for name, group in d.groupby("Compare"):
            if group["Year"].nunique() > 1:
                slopes[str(name)] = LinearRegression().fit(group[["Year"]], group["Value"]).coef_[0]
        if slopes:
            slope_columns = st.columns(min(3, len(slopes)))
            slope_unit = "days per year" if result_unit == "Number" else "percentage points per year"
            for i, (name, slope) in enumerate(slopes.items()):
                with slope_columns[i % len(slope_columns)]:
                    with st.container(border=True):
                        st.markdown(f"**{name}**")
                        st.metric("Fitted slope", f"{slope:+.2f} {slope_unit}",
                                  "Upward" if slope > 0.005 else "Downward" if slope < -0.005 else "Nearly flat")
        else:
            st.info("A linear trend needs observed values from more than one year.")

with st.expander("Limitations and methods"):
    st.write("Render runs the smolagents workflow with retrieval, coverage, and analysis tools. The summary is based on selected CDC records. Linear regression describes the historical slope; it is not a forecast. Missing values are not zero, and population indicators do not explain causes or provide medical advice.")


