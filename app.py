import os
import json
import requests
import pandas as pd
import plotly.express as px
import streamlit as st
from sklearn.linear_model import LinearRegression
from evaluation import score_benchmark_summary

API = os.getenv("RENDER_API_BASE", "https://cdc-mental-health-agent-api.onrender.com").rstrip("/")


def render_summary(explanation):
    """Format the existing AI response for scanning without changing its claims."""
    text = str(explanation or "").strip()
    if not text:
        st.info("No summary text was returned for this selection.")
        return

    lines = [line.strip() for line in text.splitlines() if line.strip()]
    bullets = []
    for line in lines:
        cleaned = line.lstrip("-*• ").strip()
        if cleaned:
            bullets.append(cleaned)
    if not bullets:
        st.markdown(text)
        return

    labels = ("key finding", "main finding", "takeaway")
    main_index = next(
        (
            index for index, line in enumerate(bullets)
            if line.lstrip("*").split(":", 1)[0].rstrip("*").strip().lower() in labels
        ),
        None,
    )
    if main_index is not None:
        main = bullets.pop(main_index)
        _, takeaway = main.split(":", 1)
        with st.container(border=True):
            st.markdown("**Main finding**")
            st.markdown(takeaway.strip().strip("*"))

    rendered = []
    for line in bullets:
        cleaned = line.strip("*").strip()
        if ":" in cleaned:
            label, detail = cleaned.split(":", 1)
            if label.strip().lower() in {
                "comparison", "trend", "data context", "coverage",
                "public health relevance", "limitation", "limitations",
            }:
                rendered.append(f"- **{label.strip()}:** {detail.strip()}")
                continue
        rendered.append(f"- {cleaned}")
    if rendered:
        st.markdown("\n".join(rendered))


st.set_page_config(page_title="Mind the Gap", page_icon="🧠", layout="wide")
st.markdown("""
<div class="mtg-hero">
  <span class="mtg-eyebrow">CDC mental-health indicators · 2019–2023</span>
  <h1>Mind the Gap</h1>
  <p class="mtg-lead">See where mental-health indicators differ, how they change over time, and which populations may merit closer public-health attention.</p>
  <p>Explore the CDC U.S. Chronic Disease Indicators by place, year, and population. Compare selected measures, spot patterns and data gaps, and identify findings worth further investigation.</p>
  <div class="mtg-note">A public-health data exploration tool. These population estimates support inquiry; they are not individual assessments or proof of cause.</div>
</div>
""", unsafe_allow_html=True)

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

st.subheader("1 · Choose an indicator")
st.caption("Start with a question, then choose a location or population to compare. The filters only show measures that fit your selection.")
question_column, estimate_column = st.columns([1.6, 1])
with question_column:
    q = st.selectbox("CDC question", o["questions"])
    u = "Number" if "average mentally unhealthy days" in q.lower() else "%"
    st.caption(f"Unit is set automatically to {u} for this question.")
@st.cache_data
def estimate_options(question, unit):
    data = pd.read_csv("data/mental_health_cdi.csv", usecols=["Question", "DataValueUnit", "DataValueType"])
    rows = data[(data["Question"] == question) & (data["DataValueUnit"] == unit)]
    return sorted(rows["DataValueType"].dropna().unique())
st.markdown("""<style>
:root{--primary-color:#9b7ae6;--background-color:#0e1018;--secondary-background-color:#191827;--text-color:#f4efff}
.stApp,[data-testid="stAppViewContainer"]{background:radial-gradient(ellipse at 8% 0%,rgba(150,111,220,.25),transparent 35%),radial-gradient(ellipse at 92% 12%,rgba(246,117,112,.16),transparent 32%),radial-gradient(ellipse at 75% 88%,rgba(241,198,91,.09),transparent 30%),#0e1018;color:#f4efff}
[data-testid="stHeader"]{background:rgba(14,16,24,.78);backdrop-filter:blur(10px)}
.block-container{max-width:1180px;padding-top:1.5rem;padding-bottom:3rem}
h1,h2,h3{color:#e6d8ff;letter-spacing:-.025em}
h1{font-size:clamp(2.4rem,5vw,3.5rem)!important}
h2{font-size:1.75rem!important}
p,label,[data-testid="stWidgetLabel"] p{color:#e3ddec;line-height:1.6}
[data-testid="stCaptionContainer"] p{color:#bcb3ca}
.mtg-hero{position:relative;overflow:hidden;margin:0 0 2rem;padding:clamp(24px,5vw,48px);border:1px solid rgba(198,177,238,.28);border-radius:24px;background:linear-gradient(125deg,rgba(93,65,137,.46),rgba(35,28,48,.84) 58%,rgba(95,53,63,.4));box-shadow:0 24px 80px rgba(0,0,0,.24)}
.mtg-hero:after{content:"";position:absolute;width:220px;height:220px;right:-80px;top:-100px;border-radius:50%;background:radial-gradient(circle,rgba(244,201,105,.32),transparent 70%);pointer-events:none}
.mtg-eyebrow{display:inline-block;padding:6px 11px;border:1px solid rgba(218,196,255,.4);border-radius:999px;background:rgba(20,17,30,.35);color:#e9dfff;font-size:.78rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
.mtg-hero h1{margin:.5rem 0 .8rem;color:#fff}
.mtg-lead{max-width:820px;font-size:clamp(1.2rem,2.5vw,1.65rem);line-height:1.35;color:#f5edff}
.mtg-note{margin-top:18px;padding:12px 15px;border-left:3px solid #f4c65b;border-radius:4px;background:rgba(244,198,91,.08);color:#f2e4bf;font-size:.92rem}
div[data-baseweb="select"]>div,div[data-baseweb="input"]>div{background:#191827!important;border-color:#54476a!important;color:#f4efff!important;border-radius:10px}
div[data-baseweb="select"]>div:hover,div[data-baseweb="input"]>div:hover{border-color:#ad91ec!important}
[data-baseweb="tag"],[data-baseweb="tag"]>span{background:#493764!important;color:#f6efff!important;border-radius:7px}
[data-baseweb="tag"] svg{fill:#f4c65b!important}
[data-baseweb="slider"] [role="slider"]{background:#c4a9ff!important;border:2px solid #fff!important;box-shadow:0 0 0 3px #624b83!important}
[data-baseweb="slider"] [data-testid="stTickBar"]{background:#624b83!important}
button[kind="primary"],button[data-testid="baseButton-primary"]{background:linear-gradient(115deg,#7756b8,#a075d8 65%,#c7748d)!important;border:1px solid #c7a8ed!important;color:#fff!important;border-radius:11px;padding:.62rem 1.15rem;font-weight:700;transition:transform .16s ease,box-shadow .16s ease,filter .16s ease}
button[kind="primary"]:hover,button[data-testid="baseButton-primary"]:hover{filter:brightness(1.1);transform:translateY(-2px);box-shadow:0 8px 24px rgba(173,125,224,.24)}
div[data-testid="stVerticalBlockBorderWrapper"]{border-color:#483953!important;border-radius:15px!important;background:linear-gradient(135deg,rgba(35,31,48,.9),rgba(22,23,34,.92))}
[data-testid="stMetric"]{background:linear-gradient(140deg,#211d30,#191827);border:1px solid #514065;border-radius:12px;padding:14px}
[data-testid="stMetricLabel"] p{color:#d3c5e8!important}[data-testid="stMetricValue"]{color:#f1dcff!important}
[data-testid="stDataFrame"]{border:1px solid #514065;border-radius:10px}
[data-testid="stExpander"]{border:1px solid #514065!important;border-radius:10px!important;background:#191827}
div[data-testid="stAlert"]{background:#241f31!important;border:1px solid #594975!important;color:#eee6f7!important;border-radius:10px}
div[data-testid="stAlert"] p{color:#eee6f7!important}
[data-testid="stPlotlyChart"]{padding:8px;border:1px solid rgba(173,145,236,.18);border-radius:14px;background:rgba(24,22,34,.62)}
div[data-testid="stMarkdownContainer"] ul{padding-left:1.35rem}
div[data-testid="stMarkdownContainer"] li{padding:.16rem 0;line-height:1.6}
div[data-testid="stMarkdownContainer"] li::marker{color:#ff8278}
div[data-testid="stHorizontalBlock"]{gap:1rem}
button[kind="secondary"],button[data-testid="baseButton-secondary"]{border:1px solid #574968!important;border-radius:9px!important;color:#eee8f7!important;background:#211d2b!important}
input,textarea{caret-color:#f4c65b!important}
@media(max-width:700px){[data-testid="stHorizontalBlock"]{gap:.5rem}.block-container{padding-left:1rem;padding-right:1rem}}
:focus-visible{outline:3px solid #f4c65b!important;outline-offset:3px}
@media(max-width:700px){.block-container{padding-top:1rem}.mtg-hero{border-radius:17px}.mtg-hero h1{font-size:2.35rem!important}}
@media(prefers-reduced-motion:reduce){*,*::before,*::after{scroll-behavior:auto!important;transition:none!important}}
</style>""",unsafe_allow_html=True)
types = estimate_options(q, u)
if not types:
    st.warning("No estimate types are available for this question and unit.")
    st.stop()
def_type = "Crude Mean" if u == "Number" else "Crude Prevalence"
with estimate_column:
    t = st.selectbox("Estimate type", types, index=types.index(def_type) if def_type in types else 0)
y0, y1 = min(o["years"]), max(o["years"])
years = st.slider("Year range", y0, y1, (y0, y1), help="Choose the period for the selected CDC indicator.")

st.subheader("2 · Choose a comparison")
st.caption("Ideas to explore: How do indicators differ across locations? Which selected populations changed over time? Where do missing observations limit a comparison?")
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

if locs and groups:
    st.caption(
        f"Selected scope · {q} · {t} · {years[0]}–{years[1]} · "
        f"{', '.join(locs)} · {', '.join(dcats)}: {', '.join(groups)}"
    )

st.subheader("3 · Generate and explore")

if st.button("Explore selected data", type="primary", use_container_width=True):
    if not locs or not groups:
        st.warning("Select at least one location and group.")
    else:
        payload = dict(data_unit=u, question=q, start_year=years[0], end_year=years[1], locations=locs,
                       demographic_categories=dcats, demographic_groups=groups, estimate_type=t)
        try:
            with st.spinner("Mind the Gap is retrieving and checking CDC Data…"):
                r = requests.post(f"{API}/analyze", json=payload, timeout=180); r.raise_for_status(); answer = r.json()
            d = pd.DataFrame(answer["analysis"]["summary_by_location_and_year"])
            if d.empty:
                if (answer.get("retrieval") or {}).get("matching_rows", 0):
                    st.warning("Matching CDC records were found, but none contain numeric values to graph.")
                else:
                    st.warning("No CDC rows match these filters. Please edit the filters and try again.")
            else:
                d["Compare"] = d["YearStart"].astype(str) if compare == "Year" else d["LocationDesc"] if compare == "Location" else d["Stratification1"]
                if compare in ("Location", "Year") and len(groups) > 1:
                    d["Compare"] = d["Compare"].astype(str) + " · " + d["Stratification1"].astype(str)
                d.rename(columns={"YearStart":"Year", "mean_value":"Value", "number_of_records":"Records"}, inplace=True)
                st.markdown("### 1 · Comparison at a glance")
                x = "Compare" if compare == "Year" else "Year"
                color = None if compare == "Year" else "Compare"
                fig = px.bar(
                    d, x=x, y="Value", color=color,
                    color_discrete_sequence=["#b79af7", "#ff8278", "#f2c75c", "#74d0bd", "#d58dbb", "#8db4e8"],
                    barmode="group", text_auto=".1f", hover_data=["Records"],
                    title=f"{q} — compared by {compare}"
                )
                fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(15,16,25,.72)",
                    font=dict(color="#eee8f7",family="Inter, system-ui, sans-serif"),
                    xaxis_gridcolor="#383246", yaxis_gridcolor="#383246",
                    title_font_size=19, title_font_color="#f1e8ff",
                    legend_title_text="Comparison group", legend=dict(bgcolor="rgba(0,0,0,0)"),
                    margin=dict(l=20,r=20,t=64,b=28)
                )
                fig.update_traces(
                    textposition="outside", cliponaxis=False, marker_line_width=1,
                    marker_line_color="rgba(246,240,255,.45)",
                )
                fig.update_yaxes(title_text="Days" if u == "Number" else "Percent (%)", rangemode="tozero", automargin=True)
                fig.update_xaxes(title_text="Year" if compare != "Year" else "Selected year", automargin=True)
                st.plotly_chart(fig, use_container_width=True)

            with st.container(border=True):
                st.markdown("### 2 · AI-generated summary")
                render_summary(answer.get("explanation", "The agent returned data without a text explanation."))

            st.markdown("### 3. Data coverage")
            quality = answer.get("quality", {})
            missing_by_location = quality.get("missing_years_by_location", {})
            observed_by_location = quality.get("years_by_location", {})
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

            coverage = answer.get("coverage", {})
            retrieval = answer.get("retrieval", {})
            matching_records = coverage.get("matching_records", retrieval.get("matching_rows"))
            records_with_values = coverage.get("records_with_numeric_values", retrieval.get("rows_with_values"))
            records_missing_values = coverage.get("records_missing_numeric_values", retrieval.get("rows_missing_values"))
            if matching_records is not None:
                coverage_columns = st.columns(3)
                coverage_columns[0].metric("Matching CDC records", matching_records)
                coverage_columns[1].metric("Records with numeric values", records_with_values or 0)
                coverage_columns[2].metric("Records missing numeric values", records_missing_values or 0)

            missing_locations = coverage.get("selected_locations_without_matching_records", [])
            missing_groups = coverage.get("selected_demographic_groups_without_matching_records", [])
            if missing_locations:
                st.warning("Selected locations with no matching records for these filters: " + ", ".join(missing_locations))
            if missing_groups:
                st.warning("Selected demographic groups with no matching records: " + ", ".join(missing_groups))

            observed_groups = coverage.get("observed_demographic_groups_by_category", {})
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

            if run_summary_check:
                checks = score_benchmark_summary(payload, answer, answer.get("explanation", ""))
                passed = sum(item["pass"] for item in checks)
                st.markdown("Benchmarking check")
                st.info(f"This summary met **{passed} of 20 evaluation criteria**. Review each result below.")
                with st.expander("Review all 20 questions"):
                    review = pd.DataFrame(checks)[["id", "question", "pass", "agent_answer", "expected_answer", "scoring_rule", "why"]].copy()
                    review["expected_answer"] = review["expected_answer"].map(lambda value: json.dumps(value, ensure_ascii=False))
                    st.dataframe(review, use_container_width=True, hide_index=True)

            st.markdown("### 4 · Historical trend")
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
                    slope_unit = "days per year" if u == "Number" else "percentage points per year"
                    for i, (name, slope) in enumerate(slopes.items()):
                        with slope_columns[i % len(slope_columns)]:
                            with st.container(border=True):
                                st.markdown(f"**{name}**")
                                st.metric("Fitted slope", f"{slope:+.2f} {slope_unit}",
                                          "Upward" if slope > 0.005 else "Downward" if slope < -0.005 else "Nearly flat")
                else:
                    st.info("A linear trend needs observed values from more than one year.")

            st.markdown("### 5 · Next steps")
            next_steps = []
            if not d.empty and compare != "Year" and d["Compare"].nunique() > 1:
                years_by_series = [
                    set(group["Year"].astype(int))
                    for _, group in d.groupby("Compare", sort=False)
                ]
                shared_years = set.intersection(*years_by_series) if years_by_series else set()
                if shared_years:
                    shared_year = max(shared_years)
                    matched = d[d["Year"].astype(int) == shared_year]
                    target = matched.loc[matched["Value"].idxmax()]
                    value_unit = "%" if u == "%" else ("days" if "day" in q.lower() else u.lower())
                    target_group = f'{target["StratificationCategory1"]}: {target["Stratification1"]}'
                    next_steps.append(
                        f'Research lead: {target_group} in {target["LocationDesc"]} had the highest observed value among the selected comparisons in {shared_year} ({target["Value"]:.1f} {value_unit}). Use this as a prompt for local research and discussion with public-health and community partners; it does not explain why the value is higher or prove which support is needed.'
                    )
                else:
                    next_steps.append(
                        "Comparison follow-up: the selected comparison series have no shared year with numeric estimates. Gather aligned observations before drawing conclusions about differences."
                    )

            if not d.empty:
                rising_groups = []
                for (location, category, group_name), series in d.groupby(
                    ["LocationDesc", "StratificationCategory1", "Stratification1"],
                    sort=False,
                ):
                    series = series.sort_values("Year")
                    if len(series) > 1 and float(series.iloc[-1]["Value"]) > float(series.iloc[0]["Value"]):
                        rising_groups.append(f"{category}: {group_name} in {location}")
                if rising_groups:
                    next_steps.append(
                        "Trend to investigate: values rose between the first and last observed years for "
                        + "; ".join(rising_groups[:3])
                        + ". Check whether the pattern persists and examine local context; the trend alone does not establish a cause."
                    )

            coverage_gaps = []
            if any(quality.get("missing_years_by_location", {}).values()):
                coverage_gaps.append("missing years")
            if missing_locations:
                coverage_gaps.append("selected locations without matching records")
            if missing_groups:
                coverage_gaps.append("selected groups without matching records")
            if records_missing_values:
                coverage_gaps.append(f"{records_missing_values} records without numeric estimates")
            if coverage_gaps:
                next_steps.append(
                    "Coverage follow-up: confirm " + ", ".join(coverage_gaps)
                    + " before interpreting the comparison or prioritizing research and support. Missing values are not zero."
                )
            else:
                next_steps.append(
                    f"Discuss the {', '.join(dcats)} / {', '.join(groups)} results with local partners and compare them with other local information before deciding what research or support is appropriate."
                )
            next_steps.append(
                "Why it matters: these population-level CDC indicators can help focus future research, but they cannot identify individual needs, establish causes, or show which intervention will work."
            )
            st.markdown("\n".join(f"- {step}" for step in next_steps))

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

with st.expander("Limitations and methods"):
    st.write("Render runs the smolagents workflow with retrieval, coverage, and analysis tools. The summary is based on selected CDC records. Linear regression describes the historical slope; it is not a forecast. Missing values are not zero, and population indicators do not explain causes or provide medical advice.")


