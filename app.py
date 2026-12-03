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
    """Format the existing AI explanation for a concise, scannable display."""
    text = str(explanation or "").strip()
    if not text:
        st.info("No summary text was returned for this selection.")
        return

    sections = {
        "Key finding": [],
        "Patterns and trends": [],
        "Why it may matter": [],
        "Data limitations": [],
    }
    aliases = {
        "key finding": "Key finding",
        "main finding": "Key finding",
        "takeaway": "Key finding",
        "patterns and trends": "Patterns and trends",
        "patterns": "Patterns and trends",
        "trend": "Patterns and trends",
        "comparison": "Patterns and trends",
        "why it matters": "Why it may matter",
        "public health relevance": "Why it may matter",
        "data limitations": "Data limitations",
        "limitations": "Data limitations",
        "limitation": "Data limitations",
        "coverage": "Data limitations",
    }
    current = None
    for raw in text.splitlines():
        line = raw.strip().lstrip("-*• ").strip()
        if not line:
            continue
        label = line.strip("#* ").rstrip(":").strip().lower()
        if label in aliases:
            current = aliases[label]
            continue
        if ":" in line:
            heading, detail = line.split(":", 1)
            if heading.strip("*# ").lower() in aliases:
                current = aliases[heading.strip("*# ").lower()]
                line = detail.strip()
                if not line:
                    continue
        if current is None:
            lower = line.lower()
            if any(term in lower for term in ("missing year", "missing value", "coverage", "incomplete", "no matching record")):
                current = "Data limitations"
            elif any(term in lower for term in ("trend", "higher", "lower", "difference", "compared", "increased", "decreased")):
                current = "Patterns and trends"
            else:
                current = "Key finding"
        if line and line not in sections[current]:
            sections[current].append(line)

    if not any(sections.values()):
        st.markdown(text)
        return

    for heading, items in sections.items():
        if items:
            st.markdown(f"**{heading}**")
            st.markdown("\\n".join(f"- {item}" for item in items[:2]))


st.set_page_config(page_title="Mind the Gap", page_icon="🧠", layout="wide")
st.markdown("""
<div class="mtg-hero">
  <span class="mtg-eyebrow">CDC mental-health indicators · 2019–2023</span>
  <h1>Mind the Gap</h1>
  <p class="mtg-lead">Discover patterns. Understand disparities. Inform public health action.</p>
  <p>Explore CDC mental-health indicators across years, locations, and populations. Find patterns, understand where comparisons are limited, and identify questions for further public-health research.</p>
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
st.caption("Start with a measure, then build a comparison. Available filters adapt to the CDC records for your selection.")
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
:root{--primary-color:#4b83af;--background-color:#0a1119;--secondary-background-color:#142231;--text-color:#e1ebf3}
.stApp,[data-testid="stAppViewContainer"]{background:radial-gradient(ellipse at 8% 0%,rgba(65,126,171,.26),transparent 36%),radial-gradient(ellipse at 92% 12%,rgba(77,143,190,.16),transparent 34%),#0a1119;color:#e1ebf3}
[data-testid="stHeader"]{background:rgba(10,17,25,.96);backdrop-filter:blur(10px)}
.block-container{max-width:1180px;padding-top:1.5rem;padding-bottom:3rem}
h1,h2,h3{color:#c9e2f4;letter-spacing:-.025em}
h1{font-size:clamp(2.4rem,5vw,3.5rem)!important}
h2{font-size:1.75rem!important}
p,label,[data-testid="stWidgetLabel"] p{color:#d6e3ee;line-height:1.6}
[data-testid="stCaptionContainer"] p{color:#9eb4c6}
.mtg-hero{position:relative;overflow:hidden;margin:0 0 2rem;padding:clamp(24px,5vw,48px);border:1px solid rgba(130,174,207,.36);border-radius:24px;background:linear-gradient(125deg,rgba(36,80,115,.68),rgba(18,33,48,.94) 58%,rgba(35,69,94,.64));box-shadow:0 24px 80px rgba(0,0,0,.24)}
.mtg-hero:after{content:"";position:absolute;width:220px;height:220px;right:-80px;top:-100px;border-radius:50%;background:radial-gradient(circle,rgba(103,166,207,.30),transparent 70%);pointer-events:none}
.mtg-eyebrow{display:inline-block;padding:6px 11px;border:1px solid rgba(161,197,222,.42);border-radius:999px;background:rgba(12,27,40,.5);color:#dceefa;font-size:.78rem;font-weight:700;letter-spacing:.08em;text-transform:uppercase}
.mtg-hero h1{margin:.5rem 0 .8rem;color:#fff}
.mtg-lead{max-width:820px;font-size:clamp(1.2rem,2.5vw,1.65rem);line-height:1.35;color:#e4eff7}
.mtg-note{margin-top:18px;padding:12px 15px;border-left:3px solid #72a9d0;border-radius:4px;background:rgba(63,119,158,.16);color:#d7e8f4;font-size:.92rem}

div[data-baseweb="select"]>div,div[data-baseweb="input"]>div{background:#111e2b!important;border-color:#35536c!important;color:#e4eef6!important;border-radius:10px}
div[data-baseweb="select"]>div:hover,div[data-baseweb="input"]>div:hover{border-color:#78acd4!important}
[data-baseweb="tag"],[data-baseweb="tag"]>span{background:#254b6b!important;color:#e5f1fa!important;border-radius:7px}
[data-baseweb="tag"] svg{fill:#cfe4f5!important}
[data-baseweb="slider"] [role="slider"]{background:#78acd4!important;border:2px solid #d2e6f4!important;box-shadow:0 0 0 3px #254b6b!important}
[data-baseweb="slider"] [data-testid="stTickBar"]{background:#345c7b!important}
button[kind="primary"],button[data-testid="baseButton-primary"]{background:linear-gradient(120deg,#285f8a,#377ca9)!important;border:1px solid #6091b6!important;color:#fff!important;border-radius:11px;padding:.62rem 1.15rem;font-weight:700;transition:transform .16s ease,box-shadow .16s ease,filter .16s ease}
button[kind="primary"]:hover,button[data-testid="baseButton-primary"]:hover{filter:brightness(1.1);transform:translateY(-2px);box-shadow:0 8px 24px rgba(86,149,194,.28)}
div[data-testid="stVerticalBlockBorderWrapper"]{border-color:#29465d!important;border-radius:15px!important;background:linear-gradient(135deg,rgba(30,58,79,.78),rgba(15,27,39,.9))}
[data-testid="stMetric"]{background:linear-gradient(140deg,#142536,#101b27);border:1px solid #29465d;border-radius:12px;padding:14px}
[data-testid="stMetricLabel"] p{color:#b8cde0!important}[data-testid="stMetricValue"]{color:#d8ebfa!important}
[data-testid="stDataFrame"]{border:1px solid #29465d;border-radius:10px}
[data-testid="stExpander"]{border:1px solid #29465d!important;border-radius:10px!important;background:#101b27}
div[data-testid="stAlert"]{background:#132a3d!important;border:1px solid #355a77!important;color:#e2eef6!important;border-radius:10px}
div[data-testid="stAlert"] p{color:#e2eef6!important}
[data-testid="stPlotlyChart"]{padding:8px;border:1px solid rgba(102,156,195,.24);border-radius:14px;background:rgba(17,30,43,.72)}
button[data-baseweb="tab"]{color:#a9c2d4!important;border-bottom:2px solid transparent!important;transition:color .16s ease,border-color .16s ease,background .16s ease}
button[data-baseweb="tab"]:hover{color:#e7f4fc!important;background:rgba(70,125,164,.12)!important}
button[data-baseweb="tab"][aria-selected="true"]{color:#e8f5fd!important;border-bottom-color:#78acd4!important}

div[data-testid="stMarkdownContainer"] ul{padding-left:1.35rem}
div[data-testid="stMarkdownContainer"] li{padding:.16rem 0;line-height:1.6}
div[data-testid="stMarkdownContainer"] li::marker{color:#78acd4}
div[data-testid="stHorizontalBlock"]{gap:1rem}
button[kind="secondary"],button[data-testid="baseButton-secondary"]{border:1px solid #35536c!important;border-radius:9px!important;color:#e4eef6!important;background:#111e2b!important}
input,textarea{caret-color:#8cc3e5!important}
@media(max-width:700px){[data-testid="stHorizontalBlock"]{gap:.5rem}.block-container{padding-left:1rem;padding-right:1rem}}
:focus-visible{outline:3px solid #8ac2e8!important;outline-offset:3px}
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
st.caption("Try a discovery question: Does this indicator change over time? Do selected populations differ? Where does missing coverage limit a fair comparison?")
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

current_payload = (
    dict(data_unit=u, question=q, start_year=years[0], end_year=years[1], locations=locs,
         demographic_categories=dcats, demographic_groups=groups, estimate_type=t)
    if locs and groups else None
)

if st.button("Explore selected data", type="primary", use_container_width=True):
    if current_payload is None:
        st.warning("Select at least one location and group.")
    else:
        try:
            with st.spinner("Retrieving and analyzing the selected CDC data…"):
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
    result_question = payload["question"]
    result_unit = payload["data_unit"]
    if current_payload != payload or compare != result_compare:
        st.info("Showing the last generated results. Select “Explore selected data” to update them for the current filters.")
    d = pd.DataFrame((answer.get("analysis") or {}).get("summary_by_location_and_year") or [])
    if not d.empty:
        d["Compare"] = (
            d["YearStart"].astype(str) if result_compare == "Year"
            else d["LocationDesc"] if result_compare == "Location"
            else d["Stratification1"]
        )
        if result_compare in ("Location", "Year") and len(payload["demographic_groups"]) > 1:
            d["Compare"] = d["Compare"].astype(str) + " · " + d["Stratification1"].astype(str)
        d.rename(columns={"YearStart": "Year", "mean_value": "Value", "number_of_records": "Records"}, inplace=True)

    quality = answer.get("quality", {}) or {}
    coverage = answer.get("coverage", {}) or {}
    retrieval = answer.get("retrieval", {}) or {}
    missing_by_location = quality.get("missing_years_by_location", {}) or {}
    observed_by_location = quality.get("years_by_location", {}) or {}
    missing_locations = coverage.get("selected_locations_without_matching_records", []) or []
    missing_groups = coverage.get("selected_demographic_groups_without_matching_records", []) or []
    matching_records = coverage.get("matching_records", retrieval.get("matching_rows"))
    records_with_values = coverage.get("records_with_numeric_values", retrieval.get("rows_with_values"))
    records_missing_values = coverage.get("records_missing_numeric_values", retrieval.get("rows_missing_values"))

    overview_tab, trends_tab, populations_tab, insights_tab = st.tabs(
        ["Overview", "Trends", "Populations", "Insights"]
    )

    with overview_tab:
        if d.empty:
            if retrieval.get("matching_rows", 0):
                st.warning("Matching CDC records were found, but none contain numeric values to graph.")
            else:
                st.warning("No CDC rows match these filters. Try a different year, location, or population.")
        else:
            st.markdown("### Comparison at a glance")
            x_axis = "Compare" if result_compare == "Year" else "Year"
            color = None if result_compare == "Year" else "Compare"
            overview_fig = px.bar(
                d, x=x_axis, y="Value", color=color,
                color_discrete_sequence=["#5b9ac5", "#8ec5e8", "#3f7c9f", "#b6d8ee", "#6f9fbd", "#7894bc"],
                barmode="group", text_auto=".1f", hover_data=["Records"],
                title=f"{result_question} — compared by {result_compare}",
            )
            overview_fig.update_layout(
                paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(11,23,35,.72)",
                font=dict(color="#d9e6f1", family="Inter, system-ui, sans-serif"),
                xaxis_gridcolor="#24384a", yaxis_gridcolor="#24384a",
                title_font_size=19, title_font_color="#d9eafa",
                legend_title_text="Comparison group", legend=dict(bgcolor="rgba(0,0,0,0)"),
                margin=dict(l=20, r=20, t=64, b=28),
            )
            overview_fig.update_traces(
                textposition="outside", cliponaxis=False, marker_line_width=1,
                marker_line_color="rgba(225,240,250,.55)",
            )
            overview_fig.update_yaxes(title_text="Days" if result_unit == "Number" else "Percent (%)", rangemode="tozero", automargin=True)
            overview_fig.update_xaxes(title_text="Year" if result_compare != "Year" else "Selected year", automargin=True)
            st.plotly_chart(overview_fig, use_container_width=True, key="overview_comparison_chart")

        st.markdown("### Public Health Insights")
        render_summary(answer.get("explanation", "The agent returned data without a text explanation."))

        st.markdown("### Data Coverage")
        if missing_by_location:
            coverage_columns = st.columns(min(3, len(missing_by_location)))
            for i, location in enumerate(missing_by_location):
                with coverage_columns[i % len(coverage_columns)]:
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
            st.warning("Selected locations with no matching records: " + ", ".join(missing_locations))
        if missing_groups:
            st.warning("Selected demographic groups with no matching records: " + ", ".join(missing_groups))

        observed_groups = coverage.get("observed_demographic_groups_by_category", {}) or {}
        group_inventory = [
            f"{category}: {', '.join(observed)}"
            for category, observed in observed_groups.items() if observed
        ]
        if group_inventory:
            st.caption(
                "Groups observed in this selection: " + "; ".join(group_inventory)
                + ". This inventory does not imply every group should have a record in every location or year."
            )

        st.markdown("### Recommended Next Steps")
        recommendations = []
        value_unit = "days" if result_unit == "Number" else "percentage points"
        if not d.empty and result_compare != "Year" and d["Compare"].nunique() > 1:
            series_years = [set(group["Year"].astype(int)) for _, group in d.groupby("Compare", sort=False)]
            shared_years = set.intersection(*series_years) if series_years else set()
            if shared_years:
                shared_year = max(shared_years)
                matched = d[d["Year"].astype(int) == shared_year]
                high = matched.loc[matched["Value"].idxmax()]
                low = matched.loc[matched["Value"].idxmin()]
                gap = float(high["Value"]) - float(low["Value"])
                if gap > 0.05:
                    recommendations.append((
                        "Check the selected group difference",
                        f"In {shared_year}, {high['Compare']} was {gap:.1f} {value_unit} higher than {low['Compare']}; compare them across other shared years and locations to see whether the gap persists.",
                    ))
            else:
                recommendations.append((
                    "Align the comparison years",
                    "The selected groups have no year with numeric estimates for every series; focus on overlapping years before interpreting a difference.",
                ))

        if not d.empty:
            trends = []
            for (location, category, group_name), series in d.groupby(
                ["LocationDesc", "StratificationCategory1", "Stratification1"], sort=False
            ):
                series = series.sort_values("Year")
                if len(series) < 2:
                    continue
                first, last = series.iloc[0], series.iloc[-1]
                change = float(last["Value"]) - float(first["Value"])
                if abs(change) > 0.05:
                    direction = "rose" if change > 0 else "fell"
                    trends.append((
                        abs(change),
                        f"{category} {group_name} in {location}: {direction} {abs(change):.1f} {value_unit} from {int(first['Year'])} to {int(last['Year'])}; check later CDC years and another selected population or location to assess whether it continues.",
                    ))
            if trends:
                trends.sort(reverse=True)
                trends_sentence = trends[0][1]
                recommendations.append(("Monitor the observed change", trends_sentence))

        coverage_gaps = []
        year_gaps = [
            f"{location}: {', '.join(map(str, years_missing))}"
            for location, years_missing in missing_by_location.items() if years_missing
        ]
        if year_gaps:
            coverage_gaps.append("missing years " + "; ".join(year_gaps[:2]))
        if missing_locations:
            coverage_gaps.append("locations without matches: " + ", ".join(missing_locations[:2]))
        if missing_groups:
            coverage_gaps.append("groups without matches: " + ", ".join(missing_groups[:2]))
        if records_missing_values:
            coverage_gaps.append(f"{records_missing_values} records without numeric estimates")
        if coverage_gaps:
            recommendations.append((
                "Investigate the coverage gaps",
                "This selection has " + "; ".join(coverage_gaps) + "; check reporting coverage before interpreting group differences because missing values are not zero.",
            ))
        if not recommendations:
            recommendations.append((
                "Build a stronger comparison",
                "No matched group difference or multi-year change is established for this selection; add available years or populations before drawing conclusions.",
            ))

        for title, sentence in recommendations[:4]:
            st.markdown(f"- **{title}:** {sentence}")

        if run_summary_check:
            checks = score_benchmark_summary(payload, answer, answer.get("explanation", ""))
            passed = sum(item["pass"] for item in checks)
            st.markdown("### Benchmarking check")
            st.info(f"This summary met **{passed} of 20 evaluation criteria**. Review each result below.")
            with st.expander("Review all 20 questions"):
                review = pd.DataFrame(checks)[["id", "question", "pass", "agent_answer", "expected_answer", "scoring_rule", "why"]].copy()
                review["expected_answer"] = review["expected_answer"].map(lambda value: json.dumps(value, ensure_ascii=False))
                st.dataframe(review, use_container_width=True, hide_index=True)

        st.markdown("### Historical trend")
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
                        st.markdown(f"**{name}**")
                        st.metric("Fitted slope", f"{slope:+.2f} {slope_unit}",
                                  "Upward" if slope > 0.005 else "Downward" if slope < -0.005 else "Nearly flat")
            else:
                st.info("A linear trend needs observed values from more than one year.")

    with trends_tab:
        st.markdown("### Explore changes over time")
        if d.empty:
            st.info("No numeric annual values are available for a trend view.")
        elif d["Year"].nunique() < 2:
            st.info("This result contains one observed year. Choose a wider year range to explore trends.")
        else:
            trend_series = sorted(d["Compare"].dropna().astype(str).unique())
            selected_series = st.multiselect(
                "Focus trend lines", trend_series, default=trend_series,
                help="Choose which retrieved comparison series to display.",
            )
            trend_data = d[d["Compare"].astype(str).isin(selected_series)]
            if trend_data.empty:
                st.info("Select at least one series to show its trend.")
            else:
                trend_fig = px.line(
                    trend_data, x="Year", y="Value", color="Compare", markers=True,
                    hover_data=["Records", "LocationDesc", "Stratification1"],
                    color_discrete_sequence=["#5b9ac5", "#8ec5e8", "#3f7c9f", "#b6d8ee", "#6f9fbd", "#7894bc"],
                    title=f"{result_question} · observed values by year",
                )
                trend_fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(11,23,35,.72)",
                    font=dict(color="#d9e6f1", family="Inter, system-ui, sans-serif"),
                    xaxis_gridcolor="#24384a", yaxis_gridcolor="#24384a",
                    legend_title_text="Comparison group", margin=dict(l=20, r=20, t=58, b=25),
                )
                trend_fig.update_yaxes(title_text="Days" if result_unit == "Number" else "Percent (%)", automargin=True)
                trend_fig.update_xaxes(title_text="Year", dtick=1)
                st.plotly_chart(trend_fig, use_container_width=True, key="trends_line_chart")
        if not d.empty:
            st.markdown("#### Linear regression")
            trend_slopes = {
                str(name): LinearRegression().fit(group[["Year"]], group["Value"]).coef_[0]
                for name, group in d.groupby("Compare")
                if group["Year"].nunique() > 1
            }
            if trend_slopes:
                slope_unit = "days per year" if result_unit == "Number" else "percentage points per year"
                slope_columns = st.columns(min(3, len(trend_slopes)))
                for index, (name, slope) in enumerate(trend_slopes.items()):
                    with slope_columns[index % len(slope_columns)]:
                        st.metric(
                            name, f"{slope:+.2f} {slope_unit}",
                            "Upward" if slope > 0.005 else "Downward" if slope < -0.005 else "Nearly flat",
                        )
            else:
                st.info("A fitted trend needs observations from more than one year.")
        st.caption("Regression describes historical change; it does not predict future outcomes.")

    with populations_tab:
        st.markdown("### Focus on demographic groups")
        if d.empty:
            st.info("No numeric estimates are available to compare populations.")
        else:
            available_groups = sorted(d["Stratification1"].dropna().astype(str).unique())
            available_locations = sorted(d["LocationDesc"].dropna().astype(str).unique())
            focus_groups = st.multiselect(
                "Show population groups", available_groups, default=available_groups,
                help="Filter the chart to groups already included in this result.",
            )
            focus_location = st.selectbox(
                "Focus location", available_locations,
                help="Choose a location from the retrieved data; this does not request new data.",
            )
            population_data = d[
                d["Stratification1"].astype(str).isin(focus_groups)
                & d["LocationDesc"].astype(str).eq(focus_location)
            ]
            if population_data.empty:
                st.info("Choose at least one available population group.")
            else:
                pop_fig = px.bar(
                    population_data, x="Year", y="Value", color="Stratification1",
                    barmode="group", text_auto=".1f", hover_data=["Records"],
                    color_discrete_sequence=["#5b9ac5", "#8ec5e8", "#3f7c9f", "#b6d8ee", "#6f9fbd", "#7894bc"],
                    title=f"{result_question} · {focus_location}",
                )
                pop_fig.update_layout(
                    paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(11,23,35,.72)",
                    font=dict(color="#d9e6f1", family="Inter, system-ui, sans-serif"),
                    xaxis_gridcolor="#24384a", yaxis_gridcolor="#24384a",
                    legend_title_text="Population group", margin=dict(l=20, r=20, t=58, b=25),
                )
                pop_fig.update_yaxes(title_text="Days" if result_unit == "Number" else "Percent (%)", rangemode="tozero", automargin=True)
                pop_fig.update_xaxes(title_text="Year", dtick=1)
                st.plotly_chart(pop_fig, use_container_width=True, key="population_focus_chart")
            if len(available_groups) < 2:
                st.caption("Only one demographic group is present in this result. Add more groups in the filters to compare populations.")

    with insights_tab:
        st.markdown("### Public Health Insights")
        render_summary(answer.get("explanation", "The agent returned data without a text explanation."))
        st.markdown("### Data context")
        if coverage_gaps:
            st.caption("Coverage findings: " + "; ".join(coverage_gaps) + ".")
        else:
            st.caption("Review the Data Coverage section in Overview for the observed record counts, years, and selected groups.")

with st.expander("Limitations and methods"):
    st.write("Render runs the smolagents workflow with retrieval, coverage, and analysis tools. The summary is based on selected CDC records. Linear regression describes the historical slope; it is not a forecast. Missing values are not zero, and population indicators do not explain causes or provide medical advice.")


