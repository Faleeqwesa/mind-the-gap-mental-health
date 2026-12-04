import os
import json
import math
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


def numeric_series(data):
    """Return finite observed values grouped by comparison series and year."""
    series = {}
    if data is None or data.empty:
        return series

    for row in data.to_dict(orient="records"):
        try:
            year = int(float(row.get("Year")))
            value = float(row.get("Value"))
        except (TypeError, ValueError):
            continue
        if not math.isfinite(value):
            continue
        name = str(row.get("Compare") or "Selected series")
        series.setdefault(name, {})[year] = value
    return series


def build_public_health_insights(
    data, unit, missing_by_location, missing_locations, missing_groups,
    records_missing_values,
):
    """Synthesize changes and comparisons directly from returned CDC estimates."""
    series = numeric_series(data)
    value_unit = "days" if unit == "Number" else "percentage points"
    sentences = []

    if len(series) == 2:
        names = list(series)
        shared_years = sorted(set(series[names[0]]) & set(series[names[1]]))
        if len(shared_years) >= 2:
            first_year, last_year = shared_years[0], shared_years[-1]
            start_values = [series[name][first_year] for name in names]
            end_values = [series[name][last_year] for name in names]
            changes = [end_values[i] - start_values[i] for i in range(2)]
            gap_start = abs(start_values[0] - start_values[1])
            gap_end = abs(end_values[0] - end_values[1])

            change_descriptions = []
            for index, name in enumerate(names):
                direction = "increased" if changes[index] > 0.05 else "decreased" if changes[index] < -0.05 else "remained about the same"
                if direction == "remained about the same":
                    change_descriptions.append(
                        f"{name} remained about the same at {format_value(start_values[index], unit)} and {format_value(end_values[index], unit)}"
                    )
                else:
                    change_descriptions.append(
                        f"{name} {direction} from {format_value(start_values[index], unit)} in {first_year} to {format_value(end_values[index], unit)} in {last_year}"
                    )

            if gap_end < gap_start - 0.05:
                gap_description = f"The difference narrowed from {gap_start:.1f} to {gap_end:.1f} {value_unit}."
            elif gap_end > gap_start + 0.05:
                gap_description = f"The difference widened from {gap_start:.1f} to {gap_end:.1f} {value_unit}."
            else:
                gap_description = f"The difference remained about {gap_end:.1f} {value_unit} at both endpoints."

            sentences.append(
                f"{change_descriptions[0]}, while {change_descriptions[1]}. "
                f"{gap_description} These endpoint comparisons describe observed estimates and do not explain why they changed."
            )
        elif len(shared_years) == 1:
            year = shared_years[0]
            first, second = (series[name][year] for name in names)
            gap = abs(first - second)
            sentences.append(
                f"In the only shared year ({year}), {names[0]} was {format_value(first, unit)} and "
                f"{names[1]} was {format_value(second, unit)}, a {gap:.1f} {value_unit} difference. "
                "One shared year cannot show whether the difference is changing over time."
            )
        else:
            sentences.append(
                "The two selected series have no year with estimates for both, so a direct location or population comparison cannot be made."
            )
            changes = []
            for name, annual_values in series.items():
                years = sorted(annual_values)
                if len(years) > 1:
                    changes.append((abs(annual_values[years[-1]] - annual_values[years[0]]), name, years, annual_values))
            if changes:
                _, name, years, annual_values = max(changes, key=lambda item: item[0])
                sentences.append(
                    f"Within {name}, the estimate changed from {format_value(annual_values[years[0]], unit)} "
                    f"in {years[0]} to {format_value(annual_values[years[-1]], unit)} in {years[-1]}."
                )
    elif len(series) > 2:
        pairs = []
        names = list(series)
        for index, first_name in enumerate(names):
            for second_name in names[index + 1:]:
                shared_years = sorted(
                    set(series[first_name]) & set(series[second_name])
                )
                if shared_years:
                    latest_year = shared_years[-1]
                    latest_gap = abs(
                        series[first_name][latest_year] - series[second_name][latest_year]
                    )
                    pairs.append((len(shared_years), latest_gap, first_name, second_name, shared_years))

        if pairs:
            _, _, first_name, second_name, shared_years = max(pairs)
            first_year, last_year = shared_years[0], shared_years[-1]
            first_start, first_end = series[first_name][first_year], series[first_name][last_year]
            second_start, second_end = series[second_name][first_year], series[second_name][last_year]
            gap_start = abs(first_start - second_start)
            gap_end = abs(first_end - second_end)
            first_direction = "increased" if first_end - first_start > 0.05 else "decreased" if first_end - first_start < -0.05 else "remained about the same"
            second_direction = "increased" if second_end - second_start > 0.05 else "decreased" if second_end - second_start < -0.05 else "remained about the same"
            if gap_end < gap_start - 0.05:
                gap_description = f"The difference narrowed from {gap_start:.1f} to {gap_end:.1f} {value_unit}."
            elif gap_end > gap_start + 0.05:
                gap_description = f"The difference widened from {gap_start:.1f} to {gap_end:.1f} {value_unit}."
            else:
                gap_description = f"The difference remained about {gap_end:.1f} {value_unit}."

            sentences.append(
                f"Among the selected series with the most overlapping years, {first_name} {first_direction} "
                f"from {format_value(first_start, unit)} to {format_value(first_end, unit)} and "
                f"{second_name} {second_direction} from {format_value(second_start, unit)} to "
                f"{format_value(second_end, unit)} between {first_year} and {last_year}. "
                f"{gap_description} These observed estimates do not explain why they changed."
            )
        else:
            sentences.append(
                "No two selected series share a year with numeric estimates, so a direct comparison is not supported."
            )

        series_changes = []
        for name, annual_values in series.items():
            years = sorted(annual_values)
            if len(years) > 1 and (not pairs or name not in (first_name, second_name)):
                change = annual_values[years[-1]] - annual_values[years[0]]
                series_changes.append((abs(change), name, years, annual_values))
        if series_changes:
            _, name, years, annual_values = max(series_changes, key=lambda item: item[0])
            sentences.append(
                f"For {name}, the estimate changed from {format_value(annual_values[years[0]], unit)} "
                f"in {years[0]} to {format_value(annual_values[years[-1]], unit)} in {years[-1]}."
            )
    elif series:
        series_changes = []
        for name, annual_values in series.items():
            years = sorted(annual_values)
            if len(years) < 2:
                continue
            values = [annual_values[year] for year in years]
            net_change = values[-1] - values[0]
            steps = [values[i] - values[i - 1] for i in range(1, len(values))]
            if net_change > 0.05:
                direction = "increased"
            elif net_change < -0.05:
                direction = "decreased"
            else:
                direction = "remained about the same"
            fluctuated = not (
                all(step >= -0.05 for step in steps)
                or all(step <= 0.05 for step in steps)
            )
            series_changes.append((abs(net_change), name, years, values, direction, fluctuated))
        if series_changes:
            _, name, years, values, direction, fluctuated = max(series_changes, key=lambda item: item[0])
            sentence = (
                f"{name} {direction} from {format_value(values[0], unit)} in {years[0]} "
                f"to {format_value(values[-1], unit)} in {years[-1]}."
            )
            if fluctuated:
                sentence += " The observed values fluctuated between those endpoints."
            elif len(values) > 2:
                sentence += " The estimates moved in the same direction at each observed step."
            sentence += " This describes the observed period and does not establish a cause or predict future values."
            sentences.append(sentence)
        elif len(series) > 1:
            sentences.append("No shared years with numeric estimates are available for a direct comparison between these selected series.")
        else:
            only_name, annual_values = next(iter(series.items()))
            year = min(annual_values)
            sentences.append(
                f"Only one year of numeric estimates is available for {only_name} ({year}), so a trend cannot be assessed."
            )

    if not sentences:
        sentences.append("No numeric estimates were returned for this selection, so a trend or direct comparison cannot be assessed.")

    # Coverage details are shown in their own section below so this remains
    # an interpretation of the selected estimates, not a second coverage report.
    return " ".join(sentences)


def build_recommended_next_steps(
    data, unit, missing_by_location, missing_locations, missing_groups,
    records_missing_values,
):
    """Recommend further inquiry only for observed changes, differences, or coverage gaps."""
    series = numeric_series(data)
    recommendations = []
    value_unit = "days" if unit == "Number" else "percentage points"
    names = list(series)
    common_years = sorted(set.intersection(*(set(values) for values in series.values()))) if len(series) > 1 else []

    if len(series) > 1 and common_years:
        first_year, last_year = common_years[0], common_years[-1]
        changes = {
            name: series[name][last_year] - series[name][first_year]
            for name in names
        }
        largest_change_name = max(changes, key=lambda name: abs(changes[name]))
        largest_change = changes[largest_change_name]
        if abs(largest_change) >= 0.05:
            direction = "increase" if largest_change > 0 else "decrease"
            recommendations.append((
                f"Investigate the {direction} in {largest_change_name}",
                f"Explore what factors or related mental-health measures may align with an {direction} of {abs(largest_change):.1f} {value_unit} from {first_year} to {last_year}; these estimates show a change but cannot identify its drivers.",
            ))

        if len(common_years) >= 2:
            start_values = {name: series[name][first_year] for name in names}
            end_values = {name: series[name][last_year] for name in names}
            start_gap = max(start_values.values()) - min(start_values.values())
            end_gap = max(end_values.values()) - min(end_values.values())
            gap_change = end_gap - start_gap
            if abs(gap_change) >= 0.1 and len(recommendations) < 3:
                pattern = "widened" if gap_change > 0 else "narrowed"
                if len(names) == 2:
                    title = f"Investigate the {pattern} difference"
                    explanation = (
                        f"Explore why the difference between {names[0]} and {names[1]} {pattern} "
                        f"from {start_gap:.1f} to {end_gap:.1f} {value_unit} between {first_year} and {last_year}; "
                        "compare related indicators or population groups to see whether the pattern extends beyond this measure."
                    )
                else:
                    title = f"Investigate the {pattern} spread across groups"
                    explanation = (
                        f"Explore which selected populations contributed to the {pattern} in the overall spread "
                        f"from {start_gap:.1f} to {end_gap:.1f} {value_unit} between {first_year} and {last_year}; "
                        "comparing related indicators may show whether the pattern is broader or specific to this measure."
                    )
                recommendations.append((title, explanation))
            elif start_gap >= 0.1 and len(recommendations) < 3:
                if len(names) == 2:
                    high_name = max(start_values, key=start_values.get)
                    low_name = min(start_values, key=start_values.get)
                    recommendations.append((
                        "Investigate the persistent difference",
                        f"Study why {high_name} and {low_name} remain separated by about {end_gap:.1f} {value_unit} at the period endpoints; additional population or service-access evidence could help identify questions for further research without assuming a cause.",
                    ))
                else:
                    recommendations.append((
                        "Investigate persistent differences across groups",
                        f"Explore why the overall spread across the selected groups remains about {end_gap:.1f} {value_unit}; additional population or related-indicator evidence could show which groups merit closer study.",
                    ))
        elif len(names) == 2 and len(common_years) == 1 and len(recommendations) < 3:
            first_value, second_value = (series[name][first_year] for name in names)
            gap = abs(first_value - second_value)
            if gap >= 0.1:
                high_name = names[0] if first_value > second_value else names[1]
                low_name = names[1] if first_value > second_value else names[0]
                recommendations.append((
                    "Investigate the observed difference",
                    f"Explore why {high_name} and {low_name} differ by {gap:.1f} {value_unit} in {first_year}; one shared year cannot show whether the difference is persistent or changing.",
                ))

    elif len(series) > 1 and not common_years:
        recommendations.append((
            "Investigate the reporting gap between groups",
            "Seek suitable state, national, or local sources with estimates for overlapping years; without a shared year, the selected data cannot show whether the groups differ.",
        ))

    elif len(series) == 1:
        name, annual_values = next(iter(series.items()))
        years = sorted(annual_values)
        if len(years) >= 2:
            change = annual_values[years[-1]] - annual_values[years[0]]
            if abs(change) >= 0.05:
                direction = "increase" if change > 0 else "decrease"
                recommendations.append((
                    f"Investigate the {direction} in {name}",
                    f"Explore what factors or related mental-health measures may align with an {direction} of {abs(change):.1f} {value_unit} from {years[0]} to {years[-1]}; the observed estimates cannot identify its cause.",
                ))

    year_gaps = [
        f"{location}: {', '.join(map(str, sorted(years_missing)))}"
        for location, years_missing in (missing_by_location or {}).items()
        if years_missing
    ]
    has_other_coverage_gaps = bool(missing_locations or missing_groups or (records_missing_values or 0) > 0)
    if (year_gaps or has_other_coverage_gaps) and len(recommendations) < 3:
        details = []
        if year_gaps:
            details.append("missing years (" + "; ".join(year_gaps[:3]) + ")")
        if missing_locations:
            details.append("locations without matching records (" + ", ".join(missing_locations[:3]) + ")")
        if missing_groups:
            details.append("groups without matching records (" + ", ".join(missing_groups[:3]) + ")")
        if records_missing_values is not None and records_missing_values > 0:
            details.append(f"{records_missing_values} records without numeric estimates")

        if year_gaps:
            missing_years = sorted({
                year
                for years_missing in (missing_by_location or {}).values()
                for year in years_missing
            })
            year_label = ", ".join(map(str, missing_years))
            title = f"Research the missing {year_label} data"
            explanation = (
                f"Look for comparable state, national, or local mental-health data for {year_label}; "
                "additional evidence could show whether the observed pattern continued during the gap."
            )
            other_gaps = [detail for detail in details if not detail.startswith("missing years")]
            if other_gaps:
                explanation += " The same selection also includes " + "; ".join(other_gaps) + "."
        elif missing_locations or missing_groups:
            title = "Gather evidence for underrepresented groups"
            explanation = (
                "Seek suitable local or community-level data for " + "; ".join(details) + "; "
                "additional community-level evidence could help describe populations absent from this result."
            )
        else:
            title = "Investigate unreported estimates"
            explanation = (
                "Seek comparable sources or additional collection for the selected records without numeric values; "
                "this can help clarify what the result cannot show, and those values remain unknown rather than zero."
            )
        if records_missing_values is not None and records_missing_values > 0:
            explanation += f" The {records_missing_values} records without numeric values remain unknown, not zero."
        recommendations.append((title, explanation))

    return recommendations[:3]


def render_public_health_insights(insights):
    st.markdown(insights)


st.set_page_config(page_title="Mind the Gap", page_icon="🧠", layout="wide")
st.title("Mind the Gap")
st.caption("A guided way to explore population-level mental health data.")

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
.intro-hero{padding:1.4rem 1.55rem;margin:.35rem 0 1.1rem;border:1px solid #2f5877;border-left:4px solid #72a9d1;border-radius:16px;background:linear-gradient(115deg,rgba(32,76,108,.52),rgba(16,31,45,.76))}
.intro-hero h2{margin:.1rem 0 .45rem;color:#d4e9f8;font-size:1.85rem!important}
.intro-hero p{max-width:850px;margin:0;color:#c1d4e3}
.question-card{min-height:112px;padding:1rem 1.05rem;border:1px solid #29465d;border-radius:13px;background:#101d29}
.question-card strong{display:block;color:#d7eafb;font-size:1rem;margin-bottom:.4rem}
.question-card span{display:block;color:#aebfd0;font-size:.9rem;line-height:1.45}
.stage-label{margin:1.45rem 0 .4rem;padding-top:.25rem;color:#87b8dd;font-size:.78rem;font-weight:700;letter-spacing:.11em;text-transform:uppercase}
</style>""",unsafe_allow_html=True)

st.markdown(
    '<section class="intro-hero"><h2>What can the data tell us?</h2>'
    '<p>Explore population-level mental health indicators across the United States. '
    'Identify patterns, compare populations, and uncover data gaps that may deserve further investigation.</p></section>',
    unsafe_allow_html=True,
)
st.markdown("#### Questions you can explore")
question_cards = [
    ("⌖  Location differences", "How do reported indicators vary across states?"),
    ("↗  Changes over time", "How have indicators changed across available years?"),
    ("◉  Population differences", "What differences appear across demographic groups?"),
    ("▦  Data gaps", "Where is information missing or limited?"),
]
question_columns = st.columns(4)
for column, (heading, description) in zip(question_columns, question_cards):
    with column:
        st.markdown(
            f'<div class="question-card"><strong>{heading}</strong><span>{description}</span></div>',
            unsafe_allow_html=True,
        )

st.markdown('<div class="stage-label">01 — Explore a question</div>', unsafe_allow_html=True)
st.subheader("Choose the question and values")
q = st.selectbox("CDC question", o["questions"])
u = "Number" if "average mentally unhealthy days" in q.lower() else "%"
st.caption(f"Unit is set automatically to {u} for this question.")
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

# Drop the previous response immediately when the current selection changes.
# This prevents old charts and narrative from appearing under new filters,
# including when the new selection returns no matching records.
if "mindgap_result" in st.session_state:
    saved_result = st.session_state["mindgap_result"]
    if (
        current_payload != saved_result.get("payload")
        or compare != saved_result.get("compare")
    ):
        del st.session_state["mindgap_result"]
        st.info("Filters changed. Generate graph and Summary to view results for this selection.")

if "mindgap_result" in st.session_state:
    saved = st.session_state["mindgap_result"]
    answer = saved["answer"]
    payload = saved["payload"]
    result_compare = saved["compare"]
    result_unit = payload["data_unit"]
    result_question = payload["question"]
    scope_id = str(abs(hash(json.dumps(payload, sort_keys=True))))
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

    st.markdown('<div class="stage-label">02 — Understand the data</div>', unsafe_allow_html=True)
    if d.empty:
        if retrieval.get("matching_rows", 0):
            st.markdown("### No numeric estimates to graph")
            st.info("Matching CDC records were found, but none contain numeric values for this selection.")
        else:
            st.markdown("### No matching data found")
            st.info("No CDC records match your current filter selections. Try adjusting the year, location, population group, or indicator.")
    else:
        st.markdown("### Comparison chart")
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
        point_labels = {}
        for row_index, row in d.iterrows():
            label = (
                f"{int(row['Year'])} · {row['LocationDesc']} · "
                f"{row['StratificationCategory1']}: {row['Stratification1']} · "
                f"{format_value(row['Value'], result_unit)}"
            )
            if label in point_labels:
                label += f" · {row['Compare']}"
            point_labels[label] = row_index

        chart_column, detail_column = st.columns([1.8, 1])
        with chart_column:
            st.plotly_chart(fig, use_container_width=True, key=f"comparison_chart_{scope_id}")
        with detail_column:
            st.markdown("#### Explore a data point")
            selected_label = st.selectbox(
                "Select a chart estimate",
                ["Choose an estimate"] + list(point_labels),
                key=f"inspect_point_{scope_id}",
                label_visibility="collapsed",
            )
            selected_row = d.loc[point_labels[selected_label]] if selected_label in point_labels else None
            if selected_row is not None:
                st.metric("Estimate", format_value(selected_row["Value"], result_unit))
                st.caption(
                    f"{int(selected_row['Year'])} · {selected_row['LocationDesc']} · "
                    f"{selected_row['StratificationCategory1']}: {selected_row['Stratification1']}"
                )

                previous = d[
                    (d["Compare"].astype(str) == str(selected_row["Compare"]))
                    & (pd.to_numeric(d["Year"], errors="coerce") < int(selected_row["Year"]))
                ].sort_values("Year")
                if not previous.empty:
                    prior = previous.iloc[-1]
                    change = float(selected_row["Value"]) - float(prior["Value"])
                    unit_name = "days" if result_unit == "Number" else "percentage points"
                    direction = "higher" if change > 0.05 else "lower" if change < -0.05 else "about the same as"
                    st.caption(
                        f"{abs(change):.1f} {unit_name} {direction} the prior observed year ({int(prior['Year'])})."
                    )

                same_year = d[
                    (pd.to_numeric(d["Year"], errors="coerce") == int(selected_row["Year"]))
                    & (d.index != selected_row.name)
                ]
                if not same_year.empty:
                    peer = same_year.loc[
                        (same_year["Value"].astype(float) - float(selected_row["Value"])).abs().idxmin()
                    ]
                    difference = float(selected_row["Value"]) - float(peer["Value"])
                    unit_name = "days" if result_unit == "Number" else "percentage points"
                    direction = "higher than" if difference > 0.05 else "lower than" if difference < -0.05 else "about the same as"
                    st.caption(
                        f"{abs(difference):.1f} {unit_name} {direction} {peer['Compare']} in {int(selected_row['Year'])}."
                    )

    st.markdown("### What Does This Mean?")
    insights = build_public_health_insights(
        d, result_unit, missing_by_location, missing_locations, missing_groups, records_missing_values
    )
    with st.container(border=True):
        render_public_health_insights(insights)
    st.caption(
        "These population-level estimates describe observed patterns, not causes or predictions. "
        "See Data Coverage for missing or unavailable records."
    )
    recommendations = build_recommended_next_steps(
        d, result_unit, missing_by_location, missing_locations, missing_groups, records_missing_values
    )

    st.markdown("### Data coverage")

    observed_by_location = quality.get("years_by_location", {}) or {}

    if payload.get("locations"):
        coverage_locations = payload["locations"]
        coverage_columns = st.columns(min(3, len(coverage_locations)))

        for i, location in enumerate(coverage_locations):
            with coverage_columns[i % len(coverage_columns)]:
                with st.container(border=True):
                    st.markdown(f"**{location}**")

                    missing_years = sorted(missing_by_location.get(location) or [])
                    observed_years = sorted(observed_by_location.get(location) or [])

                    if missing_years:
                        st.warning("Missing years: " + ", ".join(map(str, missing_years)))
                    elif observed_years:
                        st.success("No missing years in the selected period.")
                    else:
                        st.info("Year coverage information is unavailable.")

                    if observed_years:
                        st.caption("Years with records: " + ", ".join(map(str, observed_years)))
    else:
        st.info("The service did not return year-coverage details for this selection.")

    if matching_records is not None:
        coverage_columns = st.columns(3)
        coverage_columns[0].metric("Matching CDC records", matching_records)
        coverage_columns[1].metric(
            "Records with numeric values",
            records_with_values if records_with_values is not None else "—"
        )
        coverage_columns[2].metric(
            "Records missing numeric values",
            records_missing_values if records_missing_values is not None else "—"
        )

    if missing_locations:
        st.warning(
            "Selected locations with no matching records for these filters: "
            + ", ".join(missing_locations)
        )

    if missing_groups:
        st.warning(
            "Selected demographic groups with no matching records: "
            + ", ".join(missing_groups)
        )

    # Benchmarking
    if run_summary_check:
        benchmark_result = score_benchmark_summary(
            payload, answer, answer.get("explanation", ""), recommendations
        )
        checks = benchmark_result["data_checks"]
        passed = sum(item["pass"] for item in checks)

        st.markdown("**Benchmarking check**")
        st.info(f"This summary met **{passed} of 20 evaluation criteria**. Review each result below.")

        with st.expander("Review all 20 questions"):
            review = pd.DataFrame(checks)[
                ["id", "question", "pass", "expected_answer", "scoring_rule", "why"]
            ].copy()
            review["expected_answer"] = review["expected_answer"].map(
                lambda value: json.dumps(value, ensure_ascii=False)
            )
            st.dataframe(review, use_container_width=True, hide_index=True)

    # Linear trend analysis
    st.markdown("### Linear Regression")

    st.write(
        "Linear regression examines how mental health indicators have changed "
        "over the observed years. It fits a straight line to the historical data "
        "to estimate the average rate and direction of change for each comparison "
        "group. This helps identify patterns, compare changes across locations "
        "or populations, and highlight areas that may need further investigation."
    )

    st.caption(
        "These results show historical patterns, not predictions of future outcomes "
        "or explanations for why changes occurred."
    )

    if d.empty:
        st.info(
            "Linear regression is unavailable because no numeric annual values were returned."
        )

    else:
        slopes = {}

        for name, group in d.groupby("Compare"):
            if group["Year"].nunique() > 1:
                slopes[str(name)] = LinearRegression().fit(
                    group[["Year"]], group["Value"]
                ).coef_[0]

        if slopes:
            slope_unit = (
                "days per year"
                if result_unit == "Number"
                else "percentage points per year"
            )

            slope_columns = st.columns(2)

            for i, (name, slope) in enumerate(slopes.items()):

                if slope > 0.005:
                    direction = "↑ Increasing"
                    color = "#15803d"
                    bg = "#f0fdf4"
                    border_color = "#bbf7d0"

                elif slope < -0.005:
                    direction = "↓ Decreasing"
                    color = "#dc2626"
                    bg = "#fef2f2"
                    border_color = "#fecaca"

                else:
                    direction = "→ Nearly unchanged"
                    color = "#64748b"
                    bg = "#f8fafc"
                    border_color = "#e2e8f0"

                with slope_columns[i % 2]:
                    st.markdown(
                        f"""
                        <div style="
                            background: {bg};
                            border: 1px solid {border_color};
                            border-radius: 12px;
                            padding: 16px 18px;
                            margin: 4px 0 12px 0;
                        ">
                            <div style="
                                color: #334155;
                                font-size: 14px;
                                font-weight: 600;
                                margin-bottom: 10px;
                            ">
                                {name}
                            </div>

                            <div style="
                                color: #1e3a8a;
                                font-size: 32px;
                                font-weight: 700;
                                line-height: 1.15;
                            ">
                                {slope:+.2f}
                            </div>

                            <div style="
                                color: #64748b;
                                font-size: 12px;
                                margin-top: 4px;
                            ">
                                {slope_unit}
                            </div>

                            <div style="
                                color: {color};
                                font-size: 13px;
                                font-weight: 650;
                                margin-top: 12px;
                            ">
                                {direction}
                            </div>
                        </div>
                        """,
                        unsafe_allow_html=True
                    )

        else:
            st.info(
                "Linear regression needs observed numeric values from more than one year."
            )
    # Recommended next steps
    st.markdown(
        '<div class="stage-label">03 — Identify what to investigate next</div>',
        unsafe_allow_html=True
    )
    st.markdown("### Where Should You Look Next?")
    st.markdown("#### Recommended Next Steps")

    if recommendations:
        for title, sentence in recommendations:
            with st.container(border=True):
                st.markdown(f"**{title}**")
                st.write(sentence)
    elif d.empty:
        st.caption(
            "No specific data-driven follow-up can be identified because no numeric estimates were returned."
        )
    else:
        st.caption(
            "These results do not identify a specific trend, difference, or coverage gap for follow-up."
        )
