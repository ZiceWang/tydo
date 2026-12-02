"""Map Typst page properties to the supported Word geometry."""


def _relative_points(value, reference):
    if isinstance(value, list):
        ratio, points = value
        return ratio * reference + points
    return value


def describe_page_layout(samples, error):
    """Resolve the supported uniform page layout, with point units for Word mapping."""
    result = {
        "source": "typst-paged",
        "page_setup": {},
        "page_number": None,
        "running_text": {},
        "issues": [],
    }
    issues = result["issues"]
    if not samples:
        result["source"] = "converter-defaults"
        issues.append(
            dict(feature="page-setup", reason=error or "No page layout sample was available.")
        )
        return result

    first = samples[0]
    dimensions = ("width", "height", "flipped", "margin", "columns", "gutter")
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
            or offset < 1
        ):
            issues.append(
                dict(
                    feature="page-numbering",
                    reason="Only continuous decimal page numbers with fixed alignment are supported.",
                )
            )
        elif all(s["header" if side == "top" else "footer"] == "auto" for s in samples):
            result["page_number"] = dict(align=align, side=side, start=offset)
    return result
