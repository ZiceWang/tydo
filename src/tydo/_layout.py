"""Map Typst page properties to the supported Word geometry."""

import json

from lxml import html

from ._source import PAGE_STATE_MARKERS

_PAGE_FIELDS = (
    "width", "height", "flipped", "margin", "columns", "gutter", "numbering", "number-align",
    "header", "header-text", "footer", "footer-text", "background", "foreground", "fill", "bleed",
)


def _page_key(state):
    return json.dumps(
        {k: state[k] for k in _PAGE_FIELDS if k != "gutter" or state["columns"] > 1},
        sort_keys=True,
    )


def paged_style_runs(samples):
    """Collect contiguous evaluated page states, excluding local column probes."""
    runs = []
    for sample in samples:
        if sample.get("kind") in ("break", "columns"):
            continue
        key = _page_key(sample)
        if not runs or runs[-1][0] != key:
            runs.append((key, []))
        runs[-1][1].append(sample)
    return runs


def recover_paged_breaks(tree, samples, *, has_page_rules, exported_breaks):
    """Bind explicit Typst breaks to editable blocks, leaving automatic pagination alone."""
    breaks = [s for s in samples if s.get("kind") == "break"]
    strong_count = sum(not s["weak"] for s in breaks)
    if not breaks or (not has_page_rules and exported_breaks == strong_count):
        return 0, []
    body = list(tree.find("body"))
    text = ["".join(node.text_content().split()) for node in body]
    # A full one-to-one flow match can identify repeated paragraphs by order.
    source_text = [(i, "".join(s.get("anchor", "").split())) for i, s in enumerate(samples) if s.get("anchor")]
    html_text = [(i, value) for i, value in enumerate(text) if value]
    ordered = (
        {sample_index: block_index for (sample_index, _), (block_index, _) in zip(source_text, html_text)}
        if [value for _, value in source_text] == [value for _, value in html_text] else {}
    )
    issues = []
    pending = []
    previous = None
    last_boundary = -1
    recovered = 0
    for sample_index, sample in enumerate(samples):
        if sample.get("kind") == "break":
            if not sample["weak"] or has_page_rules:
                pending.append(sample)
            continue
        if sample.get("kind") == "columns":
            continue
        before = previous
        previous = sample
        events = []
        if before is not None:
            events = [e for e in pending if before["physical"] < e["physical"] <= sample["physical"]]
        pending.clear()
        if not events or _page_key(before) != _page_key(sample):
            continue

        page = sample["physical"]
        right = "".join(sample.get("anchor", "").split())
        left = "".join(before.get("anchor", "").split())
        if sample_index in ordered:
            candidates = [ordered[sample_index]]
        else:
            candidates = [
                i for i, value in enumerate(text) if right and value and i > last_boundary
                and (value.startswith(right) or body[i].tag in ("h1", "h2", "h3", "h4", "h5", "h6")
                     and value.endswith(right))
            ]
        if left:
            candidates = [i for i in candidates if any(left in value for value in text[:i])]
        if len(candidates) != 1:
            # An explicit break which already exists in the HTML needs no new anchor.
            if all(not e["weak"] for e in events) and exported_breaks == strong_count:
                continue
            issues.append(dict(
                feature="page-break-boundary", source_page=page,
                reason="The Typst page break could not be matched to a unique editable block.",
            ))
            continue

        [index] = candidates
        last_boundary = index
        previous_blocks = range(index - 1, -1, -1)
        existing = 0
        for k in previous_blocks:
            if text[k] or body[k].xpath('descendant-or-self::img | descendant-or-self::math | descendant-or-self::table'):
                break
            existing += body[k].get("data-tw") == "page-break"
        if any(e["to"] is not None for e in events):
            issues.append(dict(feature="page-break-parity", source_page=page,
                               reason="The Typst odd/even page break was not transferred."))
            continue
        missing = max(0, len({event["physical"] for event in events}) - existing)
        for _ in range(missing):
            body[index].addprevious(html.Element("p", {"data-tw": "page-break"}))
        recovered += missing
    return recovered, issues


def describe_set_page_ranges(tree, paged_runs):
    """Match page settings at Word flow boundaries without source HTML annotations."""
    markers = tree.xpath(PAGE_STATE_MARKERS)
    try:
        return _match_page_ranges(tree, markers, paged_runs)
    finally:
        for mark in markers:
            mark.drop_tag()


def _match_page_ranges(tree, markers, paged_runs):
    body = tree.find("body")
    blocks = list(body)
    styles = {}
    keys_by_value = {}
    for mark in markers:
        for ancestor in mark.iterancestors():
            if ancestor.getparent() is body:
                value = mark.get("data-tydo-page-state")
                if value not in keys_by_value:
                    keys_by_value[value] = _page_key(json.loads(value))
                styles.setdefault(ancestor, set()).add(keys_by_value[value])
                break
    if any(len(keys) != 1 for keys in styles.values()):
        return {}, [], "A page setting changes inside one HTML block and could not be separated safely."

    html_runs = []
    last = None
    for position, node in enumerate(blocks):
        if node not in styles:
            continue
        key = next(iter(styles[node]))
        if not html_runs or html_runs[-1][0] != key:
            if last is not None and any(
                block.text_content().strip() or block.xpath('descendant-or-self::img | descendant-or-self::math | descendant-or-self::table')
                for block in blocks[last + 1:position]
            ):
                return {}, [], "A visible block near a page change had no evaluated HTML page settings."
            html_runs.append((key, position))
        last = position
    if [key for key, _ in html_runs] != [key for key, _ in paged_runs]:
        return {}, [], "Paged and HTML content have different sequences of evaluated page settings."

    scopes, bounds = {}, []
    previous_page = 0
    for index, ((_, samples), (_, start)) in enumerate(zip(paged_runs, html_runs, strict=True)):
        first_page = min(s["physical"] for s in samples)
        last_page = max(s["physical"] for s in samples)
        if first_page <= previous_page:
            return {}, [], "A changed page setting did not begin on a separate Typst page."
        previous_page = last_page
        ident = f"set-page-{index + 1}"
        scope = describe_page_layout(samples, None, section_start=first_page)
        scope["source_pages"] = [first_page, last_page]
        offsets = {s["logical"] - s["physical"] for s in samples}
        if len(offsets) == 1:
            logical_start = first_page + next(iter(offsets))
            if logical_start > 0:
                scope["page_counter_start"] = logical_start
        scopes[ident] = scope
        bounds.append((ident, blocks[start] if index else None))
    return scopes, bounds, None


def describe_page_scopes(tree, samples, error):
    """Match HTML page scopes to paired anchors in Typst's paged flow."""
    nodes = tree.xpath('//*[@data-tw-page-id and (@data-tw="page" or @data-tw="front-page")]')
    if not nodes:
        return describe_page_layout(samples, error), {}, []

    ids = [node.get("data-tw-page-id") for node in nodes]
    bounds = []
    for index, sample in enumerate(samples):
        if (anchor := sample.get("boundary")) is not None:
            bounds.append((index, anchor))
    expected = [dict(id=ident, edge=edge) for ident in ids for edge in ("start", "end")]
    if len(set(ids)) != len(ids) or [anchor for _, anchor in bounds] != expected:
        reason = error or "Each unique HTML page ID needs ordered, matching paged start and end anchors."
        return describe_page_layout(samples, error), {}, [dict(feature="page-anchor", reason=reason)]

    outside = []
    start = 0
    scopes = {}
    for ident, (lo, _), (hi, _) in zip(ids, bounds[::2], bounds[1::2]):
        outside.extend(samples[start:lo])
        layout = describe_page_layout(samples[lo:hi + 1], None, section_start=samples[lo]["physical"])
        layout["source_pages"] = [samples[lo]["physical"], samples[hi]["physical"]]
        scopes[ident] = layout
        start = hi + 1
    outside.extend(samples[start:])
    if any(sample.get("kind") not in ("break", "columns") for sample in outside):
        main = describe_page_layout(outside, error)
    else:
        # A document made entirely of anchored pages needs only a template geometry.
        main = dict(next(iter(scopes.values())))
        main.update(issues=[], page_number=None, running_text={}, body_columns=None)
    return main, scopes, []


def _relative_points(value, reference):
    if isinstance(value, list):
        ratio, points = value
        return ratio * reference + points
    return value


def describe_page_layout(samples, error, *, section_start=1):
    """Resolve the supported uniform page layout, with point units for Word mapping."""
    result = {
        "source": "typst-paged",
        "page_setup": {},
        "page_number": None,
        "running_text": {},
        "paragraph": {},
        "body_columns": None,
        "issues": [],
    }
    issues = result["issues"]
    columns_samples = [s for s in (samples or []) if s.get("kind") == "columns"]
    samples = [s for s in (samples or []) if s.get("kind") not in ("break", "columns")]
    if not samples:
        result["source"] = "converter-defaults"
        issues.append(
            dict(feature="page-setup", reason=error or "No page layout sample was available.")
        )
        return result

    first = samples[0]
    dimensions = ("width", "height", "flipped", "margin", "columns")
    if first["columns"] > 1:
        dimensions += ("gutter",)
    if any(any(s[k] != first[k] for k in dimensions) for s in samples):
        issues.append(
            dict(
                feature="page-setup",
                reason="Page settings change within the source. Used the first observed layout.",
            )
        )
    width, height = first["width"], first["height"]
    if not all(isinstance(n, (int, float)) and 0 < n <= 1584 for n in (width, height)):
        issues.append(
            dict(feature="page-size", reason="Auto or out-of-range page dimensions. Used A4.")
        )
        width, height = 210 * 72 / 25.4, 297 * 72 / 25.4
    elif first["flipped"]:
        width, height = height, width
    auto_margin = min(width, height) * 2.5 / 21
    margin = first["margin"]
    if isinstance(margin, dict) and ("inside" in margin or "outside" in margin):
        issues.append(
            dict(feature="margins", reason="Mirrored inside/outside margins were not mapped.")
        )
    margins = {}
    for edge, axis in (("left", "x"), ("right", "x"), ("top", "y"), ("bottom", "y")):
        value = (
            margin.get(edge, margin.get(axis, margin.get("rest", "auto")))
            if isinstance(margin, dict)
            else margin
        )
        if value == "auto":
            value = auto_margin
        value = _relative_points(value, width if axis == "x" else height)
        if not isinstance(value, (int, float)) or value < 0:
            issues.append(
                dict(
                    feature=f"margin-{edge}",
                    reason="Relative margin was not resolved. Used the automatic margin.",
                )
            )
            value = auto_margin
        margins[edge] = value
    if margins["left"] + margins["right"] >= width or margins["top"] + margins["bottom"] >= height:
        issues.append(
            dict(
                feature="margins",
                reason="The page has no positive text area. Used automatic margins.",
            )
        )
        margins = dict.fromkeys(margins, auto_margin)
    text_width = width - margins["left"] - margins["right"]
    columns = first["columns"]
    gutter = _relative_points(first["gutter"], text_width)
    if columns not in range(1, 5):
        issues.append(
            dict(
                feature="columns",
                reason=f"{columns} columns are outside the supported 1–4 column subset. Used one column.",
            )
        )
        columns = 1
    if columns == 1:
        gutter = 0
    elif not isinstance(gutter, (int, float)) or not 0 <= gutter * (columns - 1) < text_width:
        issues.append(
            dict(
                feature="column-gap",
                reason="Column gap was not resolved. Used a fallback capped at 7 mm.",
            )
        )
        gutter = min(7 * 72 / 25.4, text_width / (2 * (columns - 1)))
    result["page_setup"] = dict(
        width=width, height=height, margins=margins, columns=columns, gutter=gutter
    )
    # Capture body paragraph typography (ignore unnumbered leading cover pages when numbered pages exist).
    numbered_samples = [s for s in samples if s.get("numbering") is not None]
    par_samples = [
        s for s in (numbered_samples or samples) if "par-justify" in s and "par-indent" in s
    ]
    if par_samples:
        indent_values = [
            s["par-indent"]
            for s in par_samples
            if isinstance(s.get("par-indent"), (int, float)) and s["par-indent"] >= 0
        ]
        if indent_values:
            # Use the modal evaluated indent and justification across body paragraphs.
            indent_pt = max(set(indent_values), key=indent_values.count)
            justify = sum(bool(s["par-justify"]) for s in par_samples) > len(par_samples) / 2
            indent_all = sum(bool(s.get("par-indent-all")) for s in par_samples) > len(par_samples) / 2
            if justify or indent_pt > 0:
                result["paragraph"] = dict(
                    justify=justify, first_line_indent=indent_pt, indent_all=indent_all
                )
    if columns == 1 and columns_samples:
        counts = {s["count"] for s in columns_samples if s.get("count") in range(2, 5)}
        if len(counts) == 1:
            col_count = next(iter(counts))
            raw_gutter = _relative_points(columns_samples[0].get("gutter"), text_width)
            if not isinstance(raw_gutter, (int, float)) or not 0 <= raw_gutter * (col_count - 1) < text_width:
                raw_gutter = min(7 * 72 / 25.4, text_width / (2 * (col_count - 1)))
            result["body_columns"] = dict(columns=col_count, gutter=raw_gutter)

    for slot in ("header", "footer"):
        if any(s[slot] != first[slot] for s in samples):
            issues.append(
                dict(feature=slot, reason=f"Changing page {slot} settings were not mapped.")
            )
        elif first[slot] == "custom":
            text = first[f"{slot}-text"]
            if text is not None and all(s[f"{slot}-text"] == text for s in samples):
                result["running_text"][slot] = text
            else:
                issues.append(
                    dict(
                        feature=slot,
                        reason=f"Only uniform plain-text page {slot} content is supported.",
                    )
                )
    for feature in ("background", "foreground", "fill", "bleed"):
        if any(s[feature] for s in samples):
            issues.append(
                dict(feature=f"page-{feature}", reason=f"Typst page {feature} was not mapped.")
            )
    numbering = first["numbering"]
    offset = first["logical"] - first["physical"] + 1
    start = offset + section_start - 1
    align, _, side = first["number-align"].partition(" + ")
    side = side or "bottom"
    if any(
        s["numbering"] != numbering
        or s["number-align"] != first["number-align"]
        or (numbering and s["logical"] - s["physical"] + 1 != offset)
        for s in samples
    ):
        issues.append(
            dict(feature="page-numbering", reason="Changing page numbering was not mapped.")
        )
    elif numbering is not None:
        if (
            numbering != "1"
            or align not in ("left", "center", "right")
            or side not in ("top", "bottom")
            or start < 1
        ):
            issues.append(
                dict(
                    feature="page-numbering",
                    reason="Only continuous decimal page numbers with fixed alignment are supported.",
                )
            )
        elif all(s["header" if side == "top" else "footer"] == "auto" for s in samples):
            result["page_number"] = dict(align=align, side=side, start=start)
    return result
