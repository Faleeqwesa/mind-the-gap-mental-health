import json
import re

def benchmark_questions(filters):
    """Build 20 evaluator questions with the current website filter values."""
    selected = (
        f"{filters['question']} | {filters['data_unit']} | {filters['estimate_type']} | "
        f"{filters['start_year']}-{filters['end_year']} | "
        f"{', '.join(filters['locations'])} | {', '.join(filters['demographic_categories'])} | "
        f"{', '.join(filters['demographic_groups'])}"
    )
    prompts = [
        f"Does the summary name the selected CDC question ({filters['question']})?",
        f"Does the summary identify the selected unit ({filters['data_unit']})?",
        f"Does the summary identify the selected estimate ({filters['estimate_type']})?",
        f"Does the summary include the start year {filters['start_year']}?",
        f"Does the summary include the end year {filters['end_year']}?",
        f"Does the summary name every selected location ({', '.join(filters['locations'])})?",
        f"Does the summary name the selected population category ({', '.join(filters['demographic_categories'])})?",
        f"Does the summary name the selected population group ({', '.join(filters['demographic_groups'])})?",
        f"Does the summary clearly describe the selected {filters['start_year']}-{filters['end_year']} time window?",
        "Does the summary report the number of matching CDC records?",
        "Does the summary report how many matching records contain numeric values?",
        "Does the summary report whether values are missing?",
        "Does the summary accurately describe observed-year coverage by location?",
        "Does the summary identify missing years without treating them as zero?",
        "Does the summary state which years are shared across the selected locations?",
        "Does the summary describe the number of returned location/population series?",
        "Does the summary report each series' first year and mean?",
        "Does the summary report each series' latest year and mean?",
        "Does the summary report each series' highest annual mean and year?",
        "Does the summary characterize each series' first-to-last direction without causal claims?",
    ]
    return [{"id": f"B{i:02d}", "question": question, "selection": selected} for i, question in enumerate(prompts, 1)]


def _series_key(row):
    return " | ".join(str(row.get(k) or "Overall") for k in ("LocationDesc", "StratificationCategory1", "Stratification1"))


def benchmark_expected(filters, result):
    """Reference facts from the existing API response; this does not call the API."""
    retrieval, quality = result.get("retrieval", {}), result.get("quality", {})
    analysis = result.get("analysis", {})
    rows = analysis.get("summary_by_location_and_year", [])
    series = {}
    for row in rows:
        series.setdefault(_series_key(row), []).append(row)
    for values in series.values():
        values.sort(key=lambda r: int(r["YearStart"]))
    first = {k: {"year": int(v[0]["YearStart"]), "mean": round(float(v[0]["mean_value"]), 3)} for k, v in series.items() if v}
    last = {k: {"year": int(v[-1]["YearStart"]), "mean": round(float(v[-1]["mean_value"]), 3)} for k, v in series.items() if v}
    highest = {}
    for k, values in series.items():
        if values:
            peak = max(float(r["mean_value"]) for r in values)
            highest[k] = {"years": sorted(int(r["YearStart"]) for r in values if abs(float(r["mean_value"]) - peak) <= 0.0005), "mean": round(peak, 3)}
    direction = {}
    for k, v in series.items():
        if not v:
            continue
        delta = float(v[-1]["mean_value"]) - float(v[0]["mean_value"])
        direction[k] = "up" if delta > 0.0005 else "down" if delta < -0.0005 else "unchanged"
    return [
        filters["question"], filters["data_unit"], filters["estimate_type"], filters["start_year"], filters["end_year"],
        sorted(filters["locations"]), sorted(filters["demographic_categories"]), sorted(filters["demographic_groups"]),
        filters["end_year"] - filters["start_year"] + 1, retrieval.get("matching_rows"),
        retrieval.get("rows_with_values", analysis.get("valid_rows_used")), retrieval.get("rows_missing_values"),
        {k: sorted(v) for k, v in quality.get("years_by_location", {}).items()},
        {k: sorted(v) for k, v in quality.get("missing_years_by_location", {}).items()},
        sorted(quality.get("years_shared_by_all_selected_locations", [])), len(series), first, last, highest, direction,
    ]


def _text_has_number(text, number, tolerance=0.05):
    try:
        target = float(number)
    except (TypeError, ValueError):
        return False
    if any(abs(float(token.replace(",", "")) - target) <= tolerance for token in re.findall(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?", text)):
        return True
    word_numbers = {
        0: ("zero", "none"), 1: ("one",), 2: ("two",), 3: ("three",), 4: ("four",),
        5: ("five",), 6: ("six",), 7: ("seven",), 8: ("eight",), 9: ("nine",),
        10: ("ten",), 11: ("eleven",), 12: ("twelve",), 13: ("thirteen",),
        14: ("fourteen",), 15: ("fifteen",), 16: ("sixteen",), 17: ("seventeen",),
        18: ("eighteen",), 19: ("nineteen",), 20: ("twenty",),
    }
    if target.is_integer() and int(target) in word_numbers:
        return any(re.search(rf"\b{word}\b", text) for word in word_numbers[int(target)])
    return False


def _expected_series(result):
    rows = (result.get("analysis") or {}).get("summary_by_location_and_year") or []
    series = {}
    for row in rows:
        try:
            year = int(row["YearStart"])
            value = float(row["mean_value"])
        except (KeyError, TypeError, ValueError):
            continue
        series.setdefault(_series_key(row), {})[year] = value
    return series


def _supported_numeric_facts(filters, result):
    """Numbers the selected API response can support, including calculated changes."""
    allowed = []
    def add(value):
        try:
            number = float(value)
        except (TypeError, ValueError):
            return
        if number == number and abs(number) != float("inf"):
            allowed.append(number)

    def walk(value):
        if isinstance(value, dict):
            for key, item in value.items():
                walk(key)
                walk(item)
        elif isinstance(value, (list, tuple, set)):
            for item in value:
                walk(item)
        elif isinstance(value, (int, float)):
            add(value)
        elif isinstance(value, str):
            for token in re.findall(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?", value):
                add(token.replace(",", ""))

    walk(filters)
    walk(benchmark_expected(filters, result))

    ignored_text_keys = {"explanation", "summary", "summary_text", "agent_answer", "answer", "message", "narrative"}
    def facts_only(value):
        if isinstance(value, dict):
            return {
                key: facts_only(item)
                for key, item in value.items()
                if str(key).casefold() not in ignored_text_keys
            }
        if isinstance(value, list):
            return [facts_only(item) for item in value]
        if isinstance(value, tuple):
            return tuple(facts_only(item) for item in value)
        return value

    walk(facts_only(result))
    retrieval = result.get("retrieval", {}) or {}
    for key in ("matching_rows", "rows_with_values", "rows_missing_values"):
        add(retrieval.get(key))
    series = _expected_series(result)
    for values in series.values():
        years = sorted(values)
        if years:
            for value in values.values():
                add(value)
            if len(years) > 1:
                add(values[years[-1]] - values[years[0]])
                for earlier, later in zip(years, years[1:]):
                    add(values[later] - values[earlier])
    names = list(series)
    for i, first_name in enumerate(names):
        for second_name in names[i + 1:]:
            shared = sorted(set(series[first_name]) & set(series[second_name]))
            for year in shared:
                add(abs(series[first_name][year] - series[second_name][year]))
            if len(shared) > 1:
                first, last = shared[0], shared[-1]
                add(abs(series[first_name][first] - series[second_name][first]))
                add(abs(series[first_name][last] - series[second_name][last]))
                add(
                    abs(series[first_name][last] - series[second_name][last])
                    - abs(series[first_name][first] - series[second_name][first])
                )
    return allowed


def _number_is_supported(value, allowed, tolerance=0.051):
    return any(abs(value - known) <= tolerance for known in allowed)


def _contains_series(text, key):
    parts = [
        part.strip().casefold()
        for part in str(key).split("|")
        if part.strip() and part.strip().casefold() not in {"overall", "unknown", "nan"}
    ]
    aliases = []
    for part in parts:
        aliases.append(part)
        if part == "united states":
            aliases.extend(("u.s.", "us", "national estimate"))
    return bool(aliases) and any(
        bool(re.search(r"\bus\b", text)) if part == "us" else part in text
        for part in aliases
    )


def _direction_terms(direction):
    return {
        "up": ("increased", "increase", "rose", "rising", "grew", "higher", "climbed"),
        "down": ("decreased", "decrease", "fell", "falling", "lower", "declined", "dropped"),
        "unchanged": ("unchanged", "stable", "flat", "remained", "stayed", "about the same"),
    }.get(direction, ())


def _quality_row(category, criterion, applicable, passed, explanation):
    status = "N/A" if not applicable else "Pass" if passed else "Miss"
    return {
        "category": category,
        "criterion": criterion,
        "status": status,
        "pass": bool(passed) if applicable else None,
        "why": explanation,
        "applicable": bool(applicable),
    }


def score_benchmark_summary(filters, result, summary, recommendations=None):
    """Score the current AI explanation and displayed recommendations with deterministic checks."""
    # API responses are JSON, but optional fields can still be null or have unexpected shapes.
    filters = filters if isinstance(filters, dict) else {}
    filters = dict(filters)
    for key in ("locations", "demographic_categories", "demographic_groups"):
        value = filters.get(key)
        filters[key] = [str(item) for item in value if item is not None] if isinstance(value, (list, tuple, set)) else ([value] if isinstance(value, str) else [])
    for key in ("question", "data_unit", "estimate_type"):
        filters[key] = str(filters.get(key, ""))
    for key in ("start_year", "end_year"):
        try:
            filters[key] = int(filters.get(key, 0))
        except (TypeError, ValueError):
            filters[key] = 0
    result = result if isinstance(result, dict) else {}
    for key in ("retrieval", "quality", "analysis", "coverage"):
        if not isinstance(result.get(key), dict):
            result[key] = {}
    response_rows = result["analysis"].get("summary_by_location_and_year")
    result["analysis"]["summary_by_location_and_year"] = [row for row in response_rows if isinstance(row, dict)] if isinstance(response_rows, list) else []
    for key in ("years_by_location", "missing_years_by_location"):
        year_map = result["quality"].get(key)
        if not isinstance(year_map, dict):
            result["quality"][key] = {}
        else:
            result["quality"][key] = {
                str(name): list(years) if isinstance(years, (list, tuple, set)) else []
                for name, years in year_map.items()
            }
    shared_years = result["quality"].get("years_shared_by_all_selected_locations")
    result["quality"]["years_shared_by_all_selected_locations"] = list(shared_years) if isinstance(shared_years, (list, tuple, set)) else []
    for key in ("selected_locations_without_matching_records", "selected_demographic_groups_without_matching_records"):
        if not isinstance(result["coverage"].get(key), list):
            result["coverage"][key] = []
    if not isinstance(recommendations, (list, tuple)):
        recommendations = []
    text = re.sub(r"\s+", " ", str(summary or "")).casefold()
    rec_items = []
    for item in recommendations or []:
        if isinstance(item, dict):
            title = str(item.get("title", ""))
            detail = str(item.get("text", item.get("explanation", "")))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            title, detail = str(item[0]), str(item[1])
        else:
            title, detail = "", str(item)
        if title or detail:
            rec_items.append({"title": title, "text": detail})
    rec_text = " ".join(f"{item['title']} {item['text']}" for item in rec_items).casefold()

    # Preserve the original 20 factual questions and their response-derived expected values.
    questions = benchmark_questions(filters)
    expected = benchmark_expected(filters, result)
    retrieval = result.get("retrieval", {}) or {}
    quality = result.get("quality", {}) or {}
    analysis = result.get("analysis", {}) or {}
    rows = analysis.get("summary_by_location_and_year", []) or []
    series_rows = {}
    for row in rows:
        series_rows.setdefault(_series_key(row), []).append(row)
    for values in series_rows.values():
        values.sort(key=lambda r: int(r["YearStart"]))

    checks = []
    checks.append(filters["question"].casefold() in text)
    checks.append(("percent" in text or "%" in text) if filters["data_unit"] == "%" else "day" in text)
    checks.append(filters["estimate_type"].casefold() in text)
    checks.append(str(filters["start_year"]) in text)
    checks.append(str(filters["end_year"]) in text)
    checks.append(all(location.casefold() in text for location in filters["locations"]))
    checks.append(all(value.casefold() in text for value in filters["demographic_categories"]))
    checks.append(all(value.casefold() in text for value in filters["demographic_groups"]))
    checks.append(str(filters["start_year"]) in text and str(filters["end_year"]) in text and "year" in text)
    matching_rows = retrieval.get("matching_rows")
    checks.append(matching_rows is not None and _text_has_number(text, matching_rows) and any(word in text for word in ("record", "row", "observation", "data point")))
    rows_with_values = retrieval.get("rows_with_values", analysis.get("valid_rows_used"))
    checks.append(rows_with_values is not None and _text_has_number(text, rows_with_values) and any(word in text for word in ("valid", "numeric", "record", "row", "data point")))
    rows_missing_values = retrieval.get("rows_missing_values")
    checks.append(rows_missing_values is not None and "missing" in text and (_text_has_number(text, rows_missing_values) or (rows_missing_values == 0 and any(word in text for word in ("none", "no missing", "complete")))))
    years_by_location = quality.get("years_by_location", {}) or {}
    observed = [year for years_for_location in years_by_location.values() for year in years_for_location]
    checks.append(bool(observed) and all(str(year) in text for year in sorted(set(observed))) and ("coverage" in text or "year" in text))
    missing_years_by_location = quality.get("missing_years_by_location", {}) or {}
    missing_years = [year for years_for_location in missing_years_by_location.values() for year in years_for_location]
    checks.append((all(str(year) in text for year in missing_years) and "missing" in text) if missing_years else any(term in text for term in ("no missing", "no gaps", "complete coverage")))
    shared = quality.get("years_shared_by_all_selected_locations", []) or []
    checks.append((all(str(year) in text for year in shared) and any(term in text for term in ("shared", "common", "across"))) if shared else any(term in text for term in ("no shared", "no common", "none")))
    checks.append(_text_has_number(text, len(series_rows)) and any(word in text for word in ("series", "groups", "populations")))
    first_points = [v[0] for v in series_rows.values() if v]
    checks.append(bool(first_points) and all(str(int(row["YearStart"])) in text and _text_has_number(text, round(float(row["mean_value"]), 1), 0.051) for row in first_points))
    last_points = [v[-1] for v in series_rows.values() if v]
    checks.append(bool(last_points) and all(str(int(row["YearStart"])) in text and _text_has_number(text, round(float(row["mean_value"]), 1), 0.051) for row in last_points))
    peak_points = []
    for values in series_rows.values():
        if values:
            peak = max(float(row["mean_value"]) for row in values)
            peak_points.append((peak, [int(row["YearStart"]) for row in values if abs(float(row["mean_value"]) - peak) <= 0.0005]))
    checks.append(bool(peak_points) and all(_text_has_number(text, round(value, 1), 0.051) and all(str(year) in text for year in years_for_peak) for value, years_for_peak in peak_points))
    direction_terms = {"up": ("up", "increas", "rose", "higher"), "down": ("down", "decreas", "fell", "lower"), "unchanged": ("unchanged", "stable", "flat")}
    checks.append(bool(series_rows) and all(any(term in text for term in direction_terms[direction]) for direction in expected[-1].values()) and not any(term in text for term in ("caused by", "causes", "because of", "leads to")))

    scoring_rules = [
        "The selected CDC question must be named accurately.",
        "The selected unit must be explicit: percent (%) or days.",
        "The selected estimate type must be named accurately.",
        "The selected start year must be correct.",
        "The selected end year must be correct.",
        "Every selected location must be named.",
        "Every selected population category must be named.",
        "Every selected population group must be named.",
        "The selected year range must be identified as a period.",
        "The matching-record count must be correct and labeled.",
        "The count of records with numeric values must be correct and labeled.",
        "The missing-record count must be correct and contextualized.",
        "Observed coverage years must match the response.",
        "Missing years must be named without treating them as zero.",
        "Shared reporting years must be named, or their absence stated.",
        "The number of returned series must be correct.",
        "Every series' first observed year and value must be correct.",
        "Every series' latest observed year and value must be correct.",
        "Every series' peak value and year must be correct.",
        "Every series' first-to-last direction must be accurate and noncausal.",
    ]
    data_checks = []
    for i, case in enumerate(questions):
        expected_text = json.dumps(expected[i], ensure_ascii=False, sort_keys=True, default=str)
        passed = bool(checks[i])
        data_checks.append({
            **case,
            "expected_answer": expected[i],
            "scoring_rule": scoring_rules[i],
            "why": (
                "The expected evidence was detected. Expected: " + expected_text
                if passed else
                "Required evidence was missing or did not match. " + scoring_rules[i] + " Expected: " + expected_text
            ),
            "pass": passed,
        })

    series = _expected_series(result)
    quality_checks = []
    sentence_source = re.sub(r"\bu\.s\.", "us", text)
    sentences = re.split(r"(?<=[.!?])\s+", sentence_source)
    direction_words = {
        "up": ("increased", "increase", "rose", "rising", "grew", "climbed", "upward"),
        "down": ("decreased", "decrease", "fell", "falling", "declined", "dropped", "downward"),
        "unchanged": ("unchanged", "stable", "flat", "remained", "stayed", "about the same"),
    }
    for name, values in series.items():
        years = sorted(values)
        if len(years) < 2:
            continue
        change = values[years[-1]] - values[years[0]]
        direction = "up" if change > 0.0005 else "down" if change < -0.0005 else "unchanged"
        series_context = " ".join(sentence for sentence in sentences if _contains_series(sentence, name))
        mentioned = bool(series_context)
        has_direction = any(term in series_context for term in direction_words[direction])
        has_endpoints = _text_has_number(series_context, values[years[0]]) and _text_has_number(series_context, values[years[-1]])
        quality_checks.append(_quality_row(
            "Pattern identification",
            f"Identify {name}'s {direction} first-to-last pattern and support it with values.",
            True,
            mentioned and has_direction and has_endpoints,
            f"Expected {direction} from {years[0]} ({values[years[0]]:.3f}) to {years[-1]} ({values[years[-1]]:.3f}); series name, direction, and endpoint values must be present.",
        ))

    pair_findings = []
    names = list(series)
    for i, first_name in enumerate(names):
        for second_name in names[i + 1:]:
            shared_years = sorted(set(series[first_name]) & set(series[second_name]))
            if not shared_years:
                continue
            first_year, last_year = shared_years[0], shared_years[-1]
            first_gap = abs(series[first_name][first_year] - series[second_name][first_year])
            last_gap = abs(series[first_name][last_year] - series[second_name][last_year])
            trend = "narrowed" if last_gap < first_gap - 0.0005 else "widened" if last_gap > first_gap + 0.0005 else "remained stable"
            pair_findings.append({
                "first": first_name, "second": second_name,
                "start_year": first_year, "end_year": last_year,
                "start_gap": first_gap, "end_gap": last_gap, "trend": trend,
            })
            if len(shared_years) >= 2:
                pair_context = text if _contains_series(text, first_name) and _contains_series(text, second_name) else ""
                trend_terms = {
                    "narrowed": ("narrow", "smaller", "closer"),
                    "widened": ("widen", "larger", "farther"),
                    "remained stable": ("stable", "unchanged", "about the same", "similar"),
                }[trend]
                passed = (
                    bool(pair_context)
                    and any(term in pair_context for term in trend_terms)
                    and _text_has_number(pair_context, first_gap)
                    and _text_has_number(pair_context, last_gap)
                )
                quality_checks.append(_quality_row(
                    "Pattern identification",
                    f"Connect {first_name} and {second_name}: report how their gap changed across shared years.",
                    True, passed,
                    f"Expected gap {first_gap:.3f} in {first_year} and {last_gap:.3f} in {last_year} ({trend}).",
                ))

    if not series:
        quality_checks.append(_quality_row(
            "Pattern identification", "Do not state a trend or comparison when no numeric estimates exist.",
            True, any(term in text for term in ("no numeric estimates", "no values", "cannot assess", "cannot compare")),
            "The response contains no numeric annual estimates.",
        ))

    if len(series) > 1:
        all_shared = set.intersection(*(set(values) for values in series.values())) if series else set()
        if not all_shared:
            limited_ok = any(term in text for term in ("no shared", "no common", "cannot be compared", "cannot compare"))
            quality_checks.append(_quality_row(
                "Pattern identification", "Avoid a direct comparison when the selected series have no shared year.",
                True, limited_ok, "No year is available for every selected series."
            ))
        elif len(all_shared) == 1:
            limited_ok = any(term in text for term in ("one shared year", "only one year", "cannot show whether", "cannot assess change"))
            quality_checks.append(_quality_row(
                "Pattern identification", "State the limitation when only one shared year is available.",
                True, limited_ok, f"Only {next(iter(all_shared))} is shared by all selected series."
            ))
    elif series and all(len(values) < 2 for values in series.values()):
        limited_ok = any(term in text for term in ("one year", "cannot assess", "cannot establish a trend", "no trend"))
        quality_checks.append(_quality_row(
            "Pattern identification", "Avoid a trend claim when only one year is available.",
            True, limited_ok, "Only one numeric year is present."
        ))

    multi_series = len(series) > 1
    shared_all_years = set.intersection(*(set(values) for values in series.values())) if series else set()
    link_terms = ("while", "whereas", "compared with", "compared to", "difference", "gap", "both", "versus", " vs ")
    interpret_terms = ("suggest", "may", "could", "indicate", "public health", "community", "population", "research", "monitor", "follow-up", "further")
    support_values = any(_text_has_number(text, value) for values in series.values() for value in values.values())
    limited_data = (
        not series
        or (multi_series and len(shared_all_years) < 2)
        or (len(series) == 1 and all(len(values) < 2 for values in series.values()))
    )
    quality_checks.extend([
        _quality_row(
            "Interpretation and public health relevance",
            "Connect multiple findings when the data supports a comparison.",
            multi_series, any(term in text for term in link_terms),
            "A comparison needs language connecting the selected series rather than listing them separately.",
        ),
        _quality_row(
            "Interpretation and public health relevance",
            "Explain a cautious public health implication or research question.",
            True, any(term in text for term in interpret_terms),
            "Look for cautious interpretive wording or public-health/research context, not an unsupported intervention claim.",
        ),
        _quality_row(
            "Interpretation and public health relevance",
            "Support the interpretation with values from the returned estimates.",
            bool(series), support_values,
            "At least one reported estimate from the response should support the explanation.",
        ),
        _quality_row(
            "Interpretation and public health relevance",
            "Do not claim the chart alone explains causes.",
            True, not any(term in text for term in ("caused by", "causes", "because of", "due to", "leads to", "resulted from")),
            "Causal explanations require evidence beyond these descriptive estimates.",
        ),
        _quality_row(
            "Interpretation and public health relevance",
            "Acknowledge when limited coverage prevents a reliable comparison or trend.",
            limited_data,
            any(term in text for term in ("cannot", "insufficient", "limited", "only one", "no shared", "incomplete")),
            "The response has limited shared-year or numeric coverage.",
        ),
    ])

    missing_years_by_location = quality.get("missing_years_by_location", {}) or {}
    actual_missing_years = {
        str(year)
        for year_list in missing_years_by_location.values()
        for year in (year_list or [])
    }
    if actual_missing_years:
        missing_context = "missing" in text or "gap" in text or "unavailable" in text
        years_present = all(year in text for year in actual_missing_years)
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Name the actual missing years and identify them as missing.",
            True, years_present and missing_context,
            "Expected missing years: " + ", ".join(sorted(actual_missing_years)),
        ))
        zero_in_gap = False
        for sentence in sentences:
            if not any(year in sentence for year in actual_missing_years):
                continue
            positive_zero = bool(re.search(r"\b(?:zero|0(?:\.0+)?)\b", sentence))
            negated_zero = bool(re.search(r"\b(?:not|never|no longer)\s+(?:treated as\s+)?(?:zero|0(?:\.0+)?)\b", sentence))
            year_zero_linked = any(
                re.search(rf"\b{re.escape(year)}\b.{{0,35}}\b(?:was|were|is|at|estimate|estimated as|value|reported as|fell to)\s*(?:zero|0(?:\.0+)?)\b", sentence)
                or re.search(rf"\b(?:zero|0(?:\.0+)?)\b.{{0,35}}\b{re.escape(year)}\b", sentence)
                for year in actual_missing_years
            ) or bool(re.search(
                r"\bmissing\b.{0,40}\b(?:treated as|assumed to be|counted as|set to)\s*(?:zero|0(?:\.0+)?)\b",
                sentence,
            ))
            missing_context_here = bool(re.search(r"\b(?:missing|unavailable|no data)\b", sentence))
            if positive_zero and year_zero_linked and missing_context_here and not negated_zero:
                zero_in_gap = True
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Do not treat a missing year as a zero estimate.",
            True, not zero_in_gap,
            "A missing year must remain unknown; it is not a zero value.",
        ))
    elif quality.get("years_by_location"):
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Report that no missing years were returned when coverage is complete.",
            True, any(term in text for term in ("no missing", "no gaps", "complete coverage", "all selected years")),
            "The structured response lists no missing years for the selected coverage.",
        ))
    else:
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Do not overstate coverage when year-level details are unavailable.",
            True, any(term in text for term in ("coverage unavailable", "coverage details", "coverage not returned", "cannot confirm")),
            "The response did not provide year-level coverage details.",
        ))

    missing_locations = (result.get("coverage") or {}).get("selected_locations_without_matching_records", []) or []
    missing_groups = (result.get("coverage") or {}).get("selected_demographic_groups_without_matching_records", []) or []
    if missing_locations or missing_groups:
        missing_entities = [str(x).casefold() for x in (missing_locations + missing_groups)]
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Name selected locations or groups with no matching records.",
            True, all(entity in text for entity in missing_entities) and any(w in text for w in ("missing", "no matching", "unavailable", "without")),
            "Expected unavailable selections: " + ", ".join(missing_locations + missing_groups),
        ))

    missing_count = retrieval.get("rows_missing_values")
    valid_count = retrieval.get("rows_with_values", analysis.get("valid_rows_used"))
    if missing_count is not None:
        count_ok = _text_has_number(text, missing_count) and any(w in text for w in ("missing", "numeric", "record", "row", "value"))
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Report the actual number of matching rows with no numeric estimate.",
            True, count_ok, f"Expected missing numeric-value count: {missing_count}."
        ))
    if valid_count is not None:
        valid_ok = _text_has_number(text, valid_count) and any(w in text for w in ("valid", "numeric", "record", "row", "value"))
        quality_checks.append(_quality_row(
            "Data limitations and reliability",
            "Report the actual number of records with numeric values.",
            True, valid_ok, f"Expected valid numeric-value count: {valid_count}."
        ))
    if not any(item["category"] == "Data limitations and reliability" for item in quality_checks):
        quality_checks.append(_quality_row(
            "Data limitations and reliability", "State a relevant reliability limitation.", True,
            any(term in text for term in ("population-level", "not a forecast", "cannot establish cause", "descriptive")),
            "A brief limitation should keep the interpretation within what the data supports.",
        ))

    has_trend_or_difference = any(
        abs(values[max(values)] - values[min(values)]) >= 0.05
        for values in series.values() if len(values) > 1
    ) or any(abs(item["end_gap"] - item["start_gap"]) >= 0.1 or item["start_gap"] >= 0.1 for item in pair_findings)
    has_coverage_issue = bool(actual_missing_years or missing_locations or missing_groups)
    if retrieval.get("rows_missing_values") not in (None, 0):
        has_coverage_issue = True
    recommendation_needed = has_trend_or_difference or has_coverage_issue
    recommendation_checks = []
    if not recommendation_needed:
        recommendation_checks.append(_quality_row(
            "Recommended Next Steps", "Do not force recommendations when no finding warrants follow-up.",
            True, not rec_items, "No material trend, comparison difference, or coverage gap warrants a specific recommendation."
        ))
    else:
        recommendation_checks.append(_quality_row(
            "Recommended Next Steps", "Provide no more than three recommendations.",
            True, len(rec_items) <= 3, f"Returned recommendation count: {len(rec_items)}."
        ))
        action_terms = ("investigate", "research", "explore", "collect", "seek", "compare", "understand", "identify", "study", "examine", "gather")
        reason_terms = ("why", "whether", "because", "could help", "may help", "to determine", "to understand", "can show", "could show", "would clarify", "deserve", "cannot identify", "cannot explain", "drivers", "remains unknown")
        forbidden = ("documentation", "metadata", "release notes", "reporting methodology", "technical details", "check the api", "check the filters")
        entity_terms = set()
        for value in filters.get("locations", []) + filters.get("demographic_groups", []) + filters.get("demographic_categories", []):
            if str(value).casefold() != "overall":
                entity_terms.add(str(value).casefold())
        for values in series.values():
            for year in values:
                entity_terms.add(str(year))
        entity_terms.update(actual_missing_years)
        question_words = [w for w in re.findall(r"[a-z]{4,}", filters.get("question", "").casefold()) if w not in {"among", "adults", "years", "older", "reported", "estimate", "question"}]
        entity_terms.update(question_words[:5])
        every_actionable = all(any(term in (item["title"] + " " + item["text"]).casefold() for term in action_terms) for item in rec_items)
        every_has_reason = all(any(term in item["text"].casefold() for term in reason_terms) for item in rec_items)
        every_relevant = all(any(term in (item["title"] + " " + item["text"]).casefold() for term in entity_terms) for item in rec_items)
        has_admin = any(term in rec_text for term in forbidden)
        recommendation_checks.extend([
            _quality_row("Recommended Next Steps", "Use an action that leads to research, investigation, or additional data.", True, bool(rec_items) and every_actionable, "Each recommendation should name a meaningful action, not an administrative check."),
            _quality_row("Recommended Next Steps", "Explain what question further work could answer and why it matters.", True, bool(rec_items) and every_has_reason, "Each explanation should state what could be learned or clarified."),
            _quality_row("Recommended Next Steps", "Tie every recommendation to a selected group, measure, year, or observed finding.", True, bool(rec_items) and every_relevant, "Each recommendation needs a traceable connection to this selected result."),
            _quality_row("Recommended Next Steps", "Avoid generic administrative tasks.", True, not has_admin, "Documentation, metadata, release-note, or technical checks do not count as useful public-health follow-up."),
        ])

    quality_checks.extend(recommendation_checks)

    category_weights = {
        "Data accuracy": 25,
        "Pattern identification": 20,
        "Interpretation and public health relevance": 20,
        "Recommended Next Steps": 20,
        "Data limitations and reliability": 15,
    }
    category_scores = {}
    for category, weight in category_weights.items():
        if category == "Data accuracy":
            passed_count = sum(checks)
            category_scores[category] = {
                "score": round(weight * passed_count / len(checks), 1),
                "max": weight, "passed": passed_count, "total": len(checks),
            }
            continue
        rows_for_category = [row for row in quality_checks if row["category"] == category and row["applicable"]]
        passed_count = sum(row["pass"] is True for row in rows_for_category)
        total = len(rows_for_category)
        category_scores[category] = {
            "score": round(weight * passed_count / total, 1) if total else 0.0,
            "max": weight, "passed": passed_count, "total": total,
        }

    analysis_text = text + " " + rec_text
    critical_errors = []
    supported_numbers = _supported_numeric_facts(filters, result)
    unsupported = []
    for match in re.finditer(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?", analysis_text):
        token = match.group(0)
        value = float(token.replace(",", ""))
        context = analysis_text[max(0, match.start() - 18):match.end() + 12]
        correct_zero_caveat = abs(value) < 1e-12 and bool(re.search(r"\b(?:not|never)\s+(?:treated as\s+)?(?:zero|0(?:\.0+)?)\b", context))
        if not correct_zero_caveat and not _number_is_supported(value, supported_numbers):
            unsupported.append(token)
    unsupported = list(dict.fromkeys(unsupported))
    if unsupported:
        calc_context = ("change", "difference", "gap", "increased", "decreased", "higher", "lower", "narrowed", "widened")
        calculation_error = False
        for match in re.finditer(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?", analysis_text):
            token = match.group(0)
            if token not in unsupported:
                continue
            context = analysis_text[max(0, match.start() - 55):match.end() + 55]
            if any(term in context for term in calc_context):
                calculation_error = True
                break
        if calculation_error:
            critical_errors.append({
                "type": "Potentially incorrect calculation",
                "detail": "Unsupported numeric value(s) appear near trend or comparison language: " + ", ".join(unsupported[:8]),
            })
        critical_errors.append({
            "type": "Invented or unsupported values",
            "detail": "Numeric value(s) were not found in the selected CDC response or calculations derived from it: " + ", ".join(unsupported[:8]),
        })

    for name, values in series.items():
        years = sorted(values)
        if len(years) < 2:
            continue
        delta = values[years[-1]] - values[years[0]]
        expected_direction = "up" if delta > 0.0005 else "down" if delta < -0.0005 else "unchanged"
        opposites = {"up": direction_words["down"], "down": direction_words["up"], "unchanged": ()}
        for sentence in sentences:
            if _contains_series(sentence, name) and expected_direction in opposites:
                if any(term in sentence for term in opposites[expected_direction]):
                    critical_errors.append({
                        "type": "Incorrect trend direction",
                        "detail": f"The text describes {name} in a direction that conflicts with the calculated {expected_direction} change.",
                    })
                    break

    for item in pair_findings:
        if item["trend"] not in ("narrowed", "widened"):
            continue
        opposite = "widen" if item["trend"] == "narrowed" else "narrow"
        if _contains_series(text, item["first"]) and _contains_series(text, item["second"]) and opposite in text:
            critical_errors.append({
                "type": "Incorrect gap calculation",
                "detail": f"The calculated gap {item['trend']}, but the explanation also describes it as {opposite}ing.",
            })
        for sentence in sentences:
            if not any(term in sentence for term in ("gap", "difference")):
                continue
            if len(pair_findings) > 1 and not (
                _contains_series(sentence, item["first"]) and _contains_series(sentence, item["second"])
            ):
                continue
            sequence = re.search(
                r"\b(?:gap|difference)\b[^.]{0,100}?\bfrom\s+(-?\d+(?:\.\d+)?)\s+to\s+(-?\d+(?:\.\d+)?)",
                sentence,
            )
            if sequence:
                reported_start, reported_end = map(float, sequence.groups())
                if not (
                    abs(reported_start - item["start_gap"]) <= 0.051
                    and abs(reported_end - item["end_gap"]) <= 0.051
                ):
                    critical_errors.append({
                        "type": "Incorrect gap calculation",
                        "detail": f"The reported gap sequence ({reported_start:g} to {reported_end:g}) does not match the calculated {item['start_gap']:.1f} to {item['end_gap']:.1f}.",
                    })
                    break

    value_year_pattern = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:days?|percent|%)?\s*(?:in|for|during)\s+(20\d{2})")
    for sentence in sentences:
        if any(term in sentence for term in ("gap", "difference")):
            continue
        named_series = [name for name in series if _contains_series(sentence, name)]
        if not named_series:
            continue
        for value_token, year_token in value_year_pattern.findall(sentence):
            year = int(year_token)
            reported_value = float(value_token)
            observed_values = [series[name][year] for name in named_series if year in series[name]]
            if observed_values and not any(abs(reported_value - actual) <= 0.051 for actual in observed_values):
                critical_errors.append({
                    "type": "Incorrect value-to-year calculation",
                    "detail": f"The sentence assigns {value_token} to a selected series in {year}, but that value does not match any selected series for that year.",
                })

    causal_sentences = re.split(r"(?<=[.!?])\s+", analysis_text)
    for sentence in causal_sentences:
        causal_patterns = (
            r"\b(?:was|were|is|are|has been|have been)\s+caused by\b",
            r"\bcauses?\s+(?:the\s+)?(?:increase|decrease|gap|difference|change)\b",
            r"\b(?:increase|decrease|change|difference|gap|estimate|trend)\b.{0,70}\b(?:because of|due to|results? from|leads? to)\b",
        )
        match = next((re.search(pattern, sentence) for pattern in causal_patterns if re.search(pattern, sentence)), None)
        if match:
            preceding = sentence[max(0, match.start() - 32):match.start()]
            if not re.search(r"\b(?:not|cannot|can't|does not|do not)\s+(?:be\s+)?$", preceding):
                critical_errors.append({
                    "type": "Unsupported causal claim",
                    "detail": "A sentence attributes an observed population estimate or change to a cause the selected data cannot establish.",
                })
                break

    for year in actual_missing_years:
        for sentence in re.split(r"(?<=[.!?])\s+", analysis_text):
            if year not in sentence:
                continue
            positive_zero = bool(re.search(r"\b(?:zero|0(?:\.0+)?)\b", sentence))
            negated_zero = bool(re.search(r"\b(?:not|never|no longer)\s+(?:treated as\s+)?(?:zero|0(?:\.0+)?)\b", sentence))
            if positive_zero and ("missing" in sentence or "unavailable" in sentence) and not negated_zero:
                critical_errors.append({
                    "type": "Missing year treated as zero",
                    "detail": f"The text associates {year} with a zero value even though that year is missing.",
                })
                break

    if not recommendation_needed and rec_items:
        for item in rec_items:
            critical_errors.append({
                "type": "Recommendation unrelated to selected findings",
                "detail": f"Recommendation '{item['title']}' is not supported by a material finding or coverage gap in this result.",
            })

    if recommendation_needed:
        for item in rec_items:
            combined = (item["title"] + " " + item["text"]).casefold()
            if not any(term in combined for term in entity_terms):
                critical_errors.append({
                    "type": "Recommendation unrelated to selected findings",
                    "detail": f"Recommendation '{item['title']}' has no detected link to the selected locations, groups, years, or indicator.",
                })
            if any(term in combined for term in forbidden):
                critical_errors.append({
                    "type": "Generic administrative recommendation",
                    "detail": f"Recommendation '{item['title']}' directs a technical or administrative check instead of meaningful research or data collection.",
                })

    critical_errors_unique = []
    seen_errors = set()
    for error in critical_errors:
        key = (error["type"], error["detail"])
        if key not in seen_errors:
            seen_errors.add(key)
            critical_errors_unique.append(error)
    critical_errors = critical_errors_unique

    total = round(sum(item["score"] for item in category_scores.values()))
    capped_total = min(total, 49) if critical_errors else total
    if rec_items:
        recommendation_score = category_scores["Recommended Next Steps"]["score"]
        usefulness = "Useful" if recommendation_score >= 16 else "Partly useful" if recommendation_score >= 10 else "Not useful"
    else:
        usefulness = "No recommendation warranted" if not recommendation_needed else "Not useful"

    factual_wins = [
        f"{item['id']}: {item['question']}"
        for item in data_checks if item["pass"]
    ]
    wins = factual_wins[:4] + [
        row["criterion"] for row in quality_checks
        if row["applicable"] and row["pass"] is True
    ]
    quality_misses = [
        row["criterion"] + " — " + row["why"]
        for row in quality_checks
        if row["applicable"] and row["pass"] is False
    ]
    factual_misses = [
        f"{item['id']}: {item['question']}"
        for item in data_checks if not item["pass"]
    ]
    misses = factual_misses + quality_misses
    return {
        "overall_score": capped_total,
        "category_scores": category_scores,
        "critical_errors": critical_errors,
        "critical_error_cap_applied": bool(critical_errors and total > 49),
        "raw_weighted_score": total,
        "data_checks": data_checks,
        "quality_checks": quality_checks,
        "what_went_well": wins[:8],
        "what_was_missed": misses[:12],
        "recommendation_usefulness": usefulness,
        "recommendation_count": len(rec_items),
        "computed_pair_findings": pair_findings,
        "scoring_note": "Deterministic checks compare the existing API explanation with response-derived facts; recommendation checks score the current Streamlit recommendation text. No model grades itself, and this evaluator does not change what is sent to the API.",
    }
