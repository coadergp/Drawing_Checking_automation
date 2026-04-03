"""
Advanced Drawing Checks — Industry-Grade Features
===================================================
GD&T, BOM, dimension extraction, surface finish, weld, thread,
standard detection, confidence scoring, custom rules, certificates,
auto-fix suggestions, heatmap, drawing score, severity filter,
email reports, multi-language OCR, annotation grouping, template
validation, revision tracking, FAI reports, 3D-2D cross-check,
annotation layers, API/CLI, duplicate detection, scale verification,
natural language descriptions, audit trail, and more.

This module is imported by check_drawings.py — do not run directly.
"""

import os
import re
import math
import time
import json
import hashlib
import smtplib
import subprocess
from pathlib import Path
from collections import Counter, defaultdict
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email.mime.text import MIMEText
from email import encoders

import numpy as np
import cv2

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    pass


# ═══════════════════════════════════════════════════════════════════════════
# 1.  GD&T  VALIDATION
# ═══════════════════════════════════════════════════════════════════════════

# GD&T symbol patterns found via OCR (Unicode + text approximations)
GDT_SYMBOL_MAP = {
    # Form tolerances
    "straightness":  ["⏤", "straightness", "—"],
    "flatness":      ["⏥", "flatness", "▱"],
    "circularity":   ["⌭", "circularity", "○", "roundness"],
    "cylindricity":  ["⌯", "cylindricity"],
    # Orientation tolerances
    "perpendicularity": ["⟂", "perpendicularity", "⊥"],
    "angularity":    ["∠", "angularity"],
    "parallelism":   ["∥", "parallelism", "//"],
    # Location tolerances
    "position":      ["⌖", "position", "⊕", "pos"],
    "concentricity": ["◎", "concentricity", "conc"],
    "symmetry":      ["⌯", "symmetry"],
    # Runout tolerances
    "runout":        ["↗", "runout", "run out"],
    "total_runout":  ["↗↗", "total runout"],
    # Profile tolerances
    "profile_line":  ["⌒", "profile of a line", "profile line"],
    "profile_surface": ["⌓", "profile of a surface", "profile surf"],
}

# Datum patterns
DATUM_PATTERN = re.compile(r"\b[A-Z]\b(?!\w)")  # Single uppercase letter alone
DATUM_FRAME_PATTERN = re.compile(
    r"[⌀Øø]?\s*\d+\.?\d*\s*\|?\s*[A-Z](?:\s*\|?\s*[A-Z])*",
    re.IGNORECASE,
)

# GD&T feature control frame: symbol | tolerance | datum(s)
FCF_PATTERN = re.compile(
    r"([⏤⏥⌭⌯⟂∠∥⌖◎↗⌒⌓⊕⊥]|position|flatness|perpendicularity|parallelism|"
    r"concentricity|runout|circularity|cylindricity|angularity|straightness|"
    r"symmetry|profile)"
    r"\s*[|]?\s*[⌀Øø]?\s*(\d+\.?\d*)"
    r"\s*[|]?\s*([A-Z](?:\s*[|,]?\s*[A-Z])*)?",
    re.IGNORECASE,
)


def check_gdt(text_regions, title_block_region, img_h, img_w, is_in_region_fn):
    """Validate GD&T annotations on the drawing."""
    errors = []
    body = [tr for tr in text_regions if not is_in_region_fn(tr, title_block_region)]
    all_body_text = " ".join(t["text"] for t in body)

    # 1. Find all GD&T symbols/keywords
    gdt_found = []
    for tr in body:
        text = tr["text"].strip()
        for gdt_type, patterns in GDT_SYMBOL_MAP.items():
            for pat in patterns:
                if pat.lower() in text.lower():
                    gdt_found.append({"type": gdt_type, "text": text, "region": tr})
                    break

    # 2. Find feature control frames
    fcf_matches = []
    for tr in body:
        m = FCF_PATTERN.search(tr["text"])
        if m:
            fcf_matches.append({
                "symbol": m.group(1),
                "tolerance": m.group(2),
                "datums": m.group(3) if m.group(3) else "",
                "region": tr,
            })

    # 3. Find datum references in the drawing
    datum_labels = set()
    for tr in body:
        text = tr["text"].strip()
        if len(text) == 1 and text.isalpha() and text.isupper():
            text_h = tr["y2"] - tr["y1"]
            text_w = tr["x2"] - tr["x1"]
            if 0.5 < text_w / max(text_h, 1) < 2.0:
                datum_labels.add(text)

    # 4. Check: GD&T symbols without complete frames
    for gdt in gdt_found:
        has_frame = False
        for fcf in fcf_matches:
            if gdt["type"].lower() in fcf["symbol"].lower():
                has_frame = True
                break
        if not has_frame and len(gdt_found) > 0:
            tr = gdt["region"]
            errors.append({
                "error_id": 0,
                "category": "GD&T",
                "description": f"GD&T symbol '{gdt['type']}' found but no complete "
                               f"feature control frame (symbol | tolerance | datum). "
                               f"Incomplete per ASME Y14.5 / ISO 1101.",
                "severity": "HIGH",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "gdt",
            })
            if len(errors) >= 5:
                break

    # 5. Check: FCF references datums that don't exist on drawing
    for fcf in fcf_matches:
        if fcf["datums"]:
            referenced = set(re.findall(r"[A-Z]", fcf["datums"]))
            missing = referenced - datum_labels
            if missing and datum_labels:
                tr = fcf["region"]
                errors.append({
                    "error_id": 0,
                    "category": "GD&T",
                    "description": f"Feature control frame references datum(s) "
                                   f"{sorted(missing)} but these are not found on "
                                   f"the drawing. Verify datum labels.",
                    "severity": "HIGH",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "gdt",
                })

    # 6. Check: Orientation/location GD&T without any datum reference
    needs_datum = {"perpendicularity", "angularity", "parallelism",
                   "position", "concentricity", "symmetry", "runout", "total_runout"}
    for fcf in fcf_matches:
        sym_lower = fcf["symbol"].lower()
        for nd in needs_datum:
            if nd in sym_lower and not fcf["datums"]:
                tr = fcf["region"]
                errors.append({
                    "error_id": 0,
                    "category": "GD&T",
                    "description": f"'{fcf['symbol']}' tolerance requires datum "
                                   f"reference(s) but none specified. "
                                   f"ASME Y14.5 / ISO 1101 requirement.",
                    "severity": "HIGH",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "gdt",
                })
                break

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 2.  BOM  CROSS-CHECK  WITH  BALLOONS
# ═══════════════════════════════════════════════════════════════════════════

def check_bom_balloons(text_regions, img_h, img_w):
    """Cross-check balloon numbers against BOM/parts list."""
    errors = []

    # Find BOM table region (usually top-right or separate table area)
    # BOM keywords
    bom_keywords = ["item", "part no", "part number", "description", "qty",
                    "quantity", "material", "bom", "bill of material",
                    "parts list", "item no"]

    bom_texts = []
    balloon_numbers = set()
    bom_item_numbers = set()

    for tr in text_regions:
        text_lower = tr["text"].lower().strip()

        # Detect BOM area text
        if any(kw in text_lower for kw in bom_keywords):
            bom_texts.append(tr)

        # Detect standalone numbers that could be balloon or BOM item numbers
        if tr["text"].strip().isdigit():
            num = int(tr["text"].strip())
            text_h = tr["y2"] - tr["y1"]
            text_w = tr["x2"] - tr["x1"]
            aspect = text_w / max(text_h, 1)

            # Balloons are typically in small square-ish regions
            if 0.3 < aspect < 3.0 and text_h < img_h * 0.03:
                # Check if this is near a BOM area (right side, table format)
                if tr["x1"] > img_w * 0.7:
                    bom_item_numbers.add(num)
                else:
                    balloon_numbers.add(num)

    if not balloon_numbers or not bom_item_numbers:
        return errors

    # Cross-check
    balloons_without_bom = balloon_numbers - bom_item_numbers
    bom_without_balloons = bom_item_numbers - balloon_numbers

    if balloons_without_bom:
        errors.append({
            "error_id": 0,
            "category": "BOM CROSS-CHECK",
            "description": f"Balloon number(s) {sorted(balloons_without_bom)} not found in "
                           f"BOM/parts list. Every balloon must reference a BOM item.",
            "severity": "HIGH",
            "x1": 0, "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.05),
            "region": "bom",
        })

    if bom_without_balloons:
        errors.append({
            "error_id": 0,
            "category": "BOM CROSS-CHECK",
            "description": f"BOM item(s) {sorted(bom_without_balloons)} not found as "
                           f"balloons on drawing. Every BOM item needs a balloon callout.",
            "severity": "MEDIUM",
            "x1": int(img_w * 0.7), "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.3),
            "region": "bom",
        })

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 3.  DRAWING  COMPARISON  (OLD  vs  NEW)
# ═══════════════════════════════════════════════════════════════════════════

def compare_drawings(img_old, img_new):
    """Compare two drawing images and highlight differences.

    Returns: (diff_image, changes_list)
        diff_image: OpenCV image with changes highlighted
        changes_list: List of change descriptions
    """
    h1, w1 = img_old.shape[:2]
    h2, w2 = img_new.shape[:2]

    # Resize to same dimensions
    target_h = max(h1, h2)
    target_w = max(w1, w2)
    old_resized = cv2.resize(img_old, (target_w, target_h))
    new_resized = cv2.resize(img_new, (target_w, target_h))

    # Convert to grayscale
    gray_old = cv2.cvtColor(old_resized, cv2.COLOR_BGR2GRAY)
    gray_new = cv2.cvtColor(new_resized, cv2.COLOR_BGR2GRAY)

    # Compute absolute difference
    diff = cv2.absdiff(gray_old, gray_new)
    _, thresh = cv2.threshold(diff, 30, 255, cv2.THRESH_BINARY)

    # Morphological cleanup
    kernel = np.ones((5, 5), np.uint8)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_CLOSE, kernel, iterations=2)
    thresh = cv2.morphologyEx(thresh, cv2.MORPH_OPEN, kernel, iterations=1)

    # Find change regions
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    # Create diff visualization
    diff_vis = new_resized.copy()
    changes = []
    min_area = target_h * target_w * 0.0005

    for i, cnt in enumerate(contours):
        area = cv2.contourArea(cnt)
        if area < min_area:
            continue

        x, y, bw, bh = cv2.boundingRect(cnt)
        cv2.rectangle(diff_vis, (x, y), (x + bw, y + bh), (0, 0, 255), 3)

        # Classify change type
        roi_old = gray_old[y:y+bh, x:x+bw]
        roi_new = gray_new[y:y+bh, x:x+bw]
        old_content = np.mean(roi_old < 128)
        new_content = np.mean(roi_new < 128)

        if old_content < 0.05 and new_content > 0.05:
            change_type = "ADDED"
            color = (0, 200, 0)
        elif old_content > 0.05 and new_content < 0.05:
            change_type = "REMOVED"
            color = (0, 0, 255)
        else:
            change_type = "MODIFIED"
            color = (0, 165, 255)

        cv2.rectangle(diff_vis, (x, y), (x + bw, y + bh), color, 3)
        cv2.putText(diff_vis, f"{change_type}", (x, y - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        changes.append({
            "type": change_type,
            "x": x, "y": y, "w": bw, "h": bh,
            "area": int(area),
        })

    # Summary
    total_diff_pixels = np.sum(thresh > 0)
    total_pixels = target_h * target_w
    diff_percent = round(total_diff_pixels / total_pixels * 100, 2)

    return diff_vis, changes, diff_percent


def generate_comparison_report(changes, diff_percent, old_name, new_name):
    """Generate text report for drawing comparison."""
    lines = []
    lines.append("DRAWING COMPARISON REPORT")
    lines.append("=" * 60)
    lines.append(f"Old Drawing: {old_name}")
    lines.append(f"New Drawing: {new_name}")
    lines.append(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 60)
    lines.append("")
    lines.append(f"Overall Change: {diff_percent}% of drawing area modified")
    lines.append(f"Total Change Regions: {len(changes)}")
    lines.append("")

    added = [c for c in changes if c["type"] == "ADDED"]
    removed = [c for c in changes if c["type"] == "REMOVED"]
    modified = [c for c in changes if c["type"] == "MODIFIED"]

    lines.append(f"  ADDED:    {len(added)} regions")
    lines.append(f"  REMOVED:  {len(removed)} regions")
    lines.append(f"  MODIFIED: {len(modified)} regions")
    lines.append("")
    lines.append("-" * 60)

    for i, c in enumerate(changes, 1):
        lines.append(f"Change #{i}: {c['type']}")
        lines.append(f"  Location: ({c['x']}, {c['y']}) size {c['w']}x{c['h']}")
        lines.append(f"  Area: {c['area']} pixels")
        lines.append("-" * 60)

    return "\n".join(lines)


# ═══════════════════════════════════════════════════════════════════════════
# 4.  DIMENSION  EXTRACTION  TO  EXCEL / CSV
# ═══════════════════════════════════════════════════════════════════════════

DIM_EXTRACT_PATTERN = re.compile(
    r"([⌀Øø]?\s*\d+\.?\d*)\s*"
    r"([±]\s*\d+\.?\d*|[+]\s*\d+\.?\d*\s*/?\s*[-]\s*\d+\.?\d*)?\s*"
    r"(mm|cm|m|in|inch|ft)?",
    re.IGNORECASE,
)


def extract_dimensions(text_regions, title_block_region, is_in_region_fn, page_num=1):
    """Extract all dimensions from drawing into structured data."""
    body = [tr for tr in text_regions if not is_in_region_fn(tr, title_block_region)]
    dimensions = []

    for tr in body:
        text = tr["text"].strip()
        matches = DIM_EXTRACT_PATTERN.finditer(text)

        for m in matches:
            value_str = m.group(1).strip()
            tolerance = m.group(2).strip() if m.group(2) else ""
            unit = m.group(3) if m.group(3) else ""

            # Skip very short matches that are likely noise
            if not re.search(r"\d", value_str):
                continue

            # Clean diameter prefix
            is_diameter = bool(re.match(r"[⌀Øø]", value_str))
            clean_value = re.sub(r"[⌀Øø]\s*", "", value_str)

            try:
                numeric = float(clean_value)
            except ValueError:
                continue

            # Skip unreasonable values
            if numeric <= 0 or numeric > 99999:
                continue

            dimensions.append({
                "page": page_num,
                "value": numeric,
                "value_text": value_str,
                "tolerance": tolerance,
                "unit": unit,
                "is_diameter": is_diameter,
                "x": (tr["x1"] + tr["x2"]) // 2,
                "y": (tr["y1"] + tr["y2"]) // 2,
                "raw_text": text,
            })

    return dimensions


def save_dimensions_csv(dimensions, output_path):
    """Save extracted dimensions to CSV file."""
    with open(output_path, "w", encoding="utf-8") as f:
        f.write("Page,Value,Tolerance,Unit,Is_Diameter,X,Y,Raw_Text\n")
        for d in dimensions:
            raw = d["raw_text"].replace('"', '""')
            tol = d["tolerance"].replace('"', '""')
            f.write(f'{d["page"]},{d["value"]},"{tol}",{d["unit"]},'
                    f'{d["is_diameter"]},{d["x"]},{d["y"]},"{raw}"\n')
    return output_path


# ═══════════════════════════════════════════════════════════════════════════
# 5.  DRAWING  STANDARD  AUTO-DETECTION
# ═══════════════════════════════════════════════════════════════════════════

def detect_drawing_standard(text_regions, title_block_region, is_in_region_fn):
    """Detect which drawing standard the drawing follows."""
    all_text = " ".join(t["text"].lower() for t in text_regions)
    tb_texts = [tr for tr in text_regions if is_in_region_fn(tr, title_block_region)]
    tb_text = " ".join(t["text"].lower() for t in tb_texts)

    scores = {"ISO": 0, "ASME": 0, "BS": 0, "DIN": 0, "JIS": 0}

    # ISO indicators
    if re.search(r"iso\s*\d{3,5}", all_text):
        scores["ISO"] += 3
    if "1st angle" in all_text or "first angle" in all_text:
        scores["ISO"] += 2
    if re.search(r"iso\s*2768|iso\s*128|iso\s*1101", all_text):
        scores["ISO"] += 2
    if re.search(r"\d+,\d+", all_text):  # Decimal comma (European)
        scores["ISO"] += 1

    # ASME indicators
    if re.search(r"asme|ansi", all_text):
        scores["ASME"] += 3
    if "3rd angle" in all_text or "third angle" in all_text:
        scores["ASME"] += 2
    if re.search(r"y14\.\d", all_text):
        scores["ASME"] += 2
    if re.search(r"\d+\.\d+", all_text) and not re.search(r"\d+,\d+", all_text):
        scores["ASME"] += 1

    # BS (British Standard) indicators
    if re.search(r"bs\s*\d{3,5}|bs\s*8888", all_text):
        scores["BS"] += 3

    # DIN indicators
    if re.search(r"din\s*\d{3,5}", all_text):
        scores["DIN"] += 3

    # JIS indicators
    if re.search(r"jis\s*[a-z]\s*\d{3,5}", all_text):
        scores["JIS"] += 3

    detected = max(scores, key=scores.get)
    confidence = scores[detected] / max(sum(scores.values()), 1)

    if scores[detected] == 0:
        detected = "UNKNOWN"
        confidence = 0

    return {
        "standard": detected,
        "confidence": round(confidence, 2),
        "scores": scores,
    }


# ═══════════════════════════════════════════════════════════════════════════
# 6.  SURFACE  FINISH  &  WELD  SYMBOL  VALIDATION
# ═══════════════════════════════════════════════════════════════════════════

SURFACE_FINISH_PATTERNS = [
    re.compile(r"Ra\s*\d+\.?\d*", re.IGNORECASE),
    re.compile(r"Rz\s*\d+\.?\d*", re.IGNORECASE),
    re.compile(r"Rt\s*\d+\.?\d*", re.IGNORECASE),
    re.compile(r"N\s*[1-9]\d?"),  # N-number surface finish
    re.compile(r"[√✓]\s*\d+\.?\d*"),  # Check mark + value
    re.compile(r"surface\s*finish", re.IGNORECASE),
]

WELD_PATTERNS = [
    re.compile(r"fillet\s*weld", re.IGNORECASE),
    re.compile(r"butt\s*weld", re.IGNORECASE),
    re.compile(r"spot\s*weld", re.IGNORECASE),
    re.compile(r"seam\s*weld", re.IGNORECASE),
    re.compile(r"weld\s*(all\s*round|around)", re.IGNORECASE),
    re.compile(r"[▽△▲▼]"),  # Weld symbols
    re.compile(r"\d+\s*[xX×]\s*\d+.*weld", re.IGNORECASE),
]


def check_surface_finish(text_regions, img_h, img_w):
    """Check surface finish annotations."""
    errors = []
    sf_found = []

    for tr in text_regions:
        text = tr["text"].strip()
        for pat in SURFACE_FINISH_PATTERNS:
            if pat.search(text):
                sf_found.append(tr)
                # Extract Ra value
                ra_match = re.search(r"Ra\s*(\d+\.?\d*)", text, re.IGNORECASE)
                if ra_match:
                    ra_val = float(ra_match.group(1))
                    # Check for unreasonable Ra values
                    if ra_val > 50:
                        errors.append({
                            "error_id": 0,
                            "category": "SURFACE FINISH",
                            "description": f"Surface finish Ra {ra_val} seems unusually "
                                           f"rough. Typical Ra values: 0.2-25 μm. Verify.",
                            "severity": "LOW",
                            "x1": tr["x1"], "y1": tr["y1"],
                            "x2": tr["x2"], "y2": tr["y2"],
                            "region": "surface_finish",
                        })
                break

    # Check consistency of surface finish values
    ra_values = []
    for tr in sf_found:
        m = re.search(r"Ra\s*(\d+\.?\d*)", tr["text"], re.IGNORECASE)
        if m:
            ra_values.append(float(m.group(1)))

    if len(ra_values) >= 2:
        # Check for huge jumps (may indicate error)
        ra_values.sort()
        if ra_values[-1] / max(ra_values[0], 0.001) > 100:
            errors.append({
                "error_id": 0,
                "category": "SURFACE FINISH",
                "description": f"Surface finish range is very wide (Ra {ra_values[0]} to "
                               f"{ra_values[-1]}). Verify all Ra values are correct.",
                "severity": "MEDIUM",
                "x1": 0, "y1": 0,
                "x2": img_w, "y2": int(img_h * 0.05),
                "region": "surface_finish",
            })

    return errors


def check_weld_symbols(text_regions, img_h, img_w):
    """Check weld symbol completeness."""
    errors = []
    welds_found = []

    for tr in text_regions:
        text = tr["text"].strip()
        for pat in WELD_PATTERNS:
            if pat.search(text):
                welds_found.append(tr)
                break

    # Weld annotations should have: type + size
    for tr in welds_found:
        text = tr["text"]
        has_size = bool(re.search(r"\d+\.?\d*\s*(mm|in|inch)?", text))
        if not has_size:
            errors.append({
                "error_id": 0,
                "category": "WELD SYMBOL",
                "description": f"Weld annotation '{text[:40]}' may be missing weld size. "
                               f"All weld symbols must specify size (ISO 2553 / AWS A2.4).",
                "severity": "MEDIUM",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "weld",
            })
            if len(errors) >= 5:
                break

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 7.  THREAD  /  FASTENER  CALLOUT  VALIDATION
# ═══════════════════════════════════════════════════════════════════════════

METRIC_THREAD_PATTERN = re.compile(
    r"M\s*(\d+\.?\d*)\s*[xX×]\s*(\d+\.?\d*)", re.IGNORECASE
)
METRIC_THREAD_SIMPLE = re.compile(r"M\s*(\d+\.?\d*)\b", re.IGNORECASE)

IMPERIAL_THREAD_PATTERN = re.compile(
    r"(\d+/?\d*)\s*[-–]\s*(\d+)\s*(UNC|UNF|UNEF|UN|TPI)", re.IGNORECASE
)

STANDARD_METRIC_SIZES = {
    1, 1.2, 1.4, 1.6, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 10, 12, 14, 16,
    18, 20, 22, 24, 27, 30, 33, 36, 39, 42, 45, 48, 52, 56, 60, 64, 68
}


def check_thread_callouts(text_regions, img_h, img_w):
    """Validate thread and fastener callout annotations."""
    errors = []
    threads_found = []

    for tr in text_regions:
        text = tr["text"].strip()

        # Check metric threads
        m = METRIC_THREAD_PATTERN.search(text)
        if m:
            diameter = float(m.group(1))
            pitch = float(m.group(2))
            threads_found.append({"type": "metric", "diameter": diameter,
                                  "pitch": pitch, "text": text, "region": tr})
        else:
            m = METRIC_THREAD_SIMPLE.search(text)
            if m:
                diameter = float(m.group(1))
                threads_found.append({"type": "metric", "diameter": diameter,
                                      "pitch": None, "text": text, "region": tr})

        # Check imperial threads
        m = IMPERIAL_THREAD_PATTERN.search(text)
        if m:
            threads_found.append({"type": "imperial", "text": text, "region": tr})

    # Validate metric thread sizes
    for thread in threads_found:
        if thread["type"] == "metric":
            d = thread["diameter"]
            if d not in STANDARD_METRIC_SIZES and d > 1:
                tr = thread["region"]
                errors.append({
                    "error_id": 0,
                    "category": "THREAD CALLOUT",
                    "description": f"Thread M{d} is not a standard ISO metric size. "
                                   f"Standard sizes: M1-M68. Verify callout.",
                    "severity": "MEDIUM",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "thread",
                })

    # Check for mixed metric and imperial threads
    metric_count = sum(1 for t in threads_found if t["type"] == "metric")
    imperial_count = sum(1 for t in threads_found if t["type"] == "imperial")

    if metric_count > 0 and imperial_count > 0:
        errors.append({
            "error_id": 0,
            "category": "THREAD CALLOUT",
            "description": f"Mixed thread standards: {metric_count} metric and "
                           f"{imperial_count} imperial threads. Use one standard "
                           f"throughout the drawing.",
            "severity": "MEDIUM",
            "x1": 0, "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.05),
            "region": "thread",
        })

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 8.  AI  CONFIDENCE  SCORING
# ═══════════════════════════════════════════════════════════════════════════

def add_confidence_scores(errors, text_regions, img_h, img_w):
    """Add confidence percentage to each error based on detection quality."""
    for err in errors:
        confidence = 50  # Base confidence

        cat = err.get("category", "")

        # Higher confidence for text-based detections
        if cat in ("TITLE BLOCK", "TOLERANCE", "SHEET NUMBER", "DECIMAL NOTATION",
                    "SYMBOL NOTATION", "REPEATED LABEL"):
            confidence = 85  # OCR-based, reliable

        # Medium confidence for geometric detections
        elif cat in ("CENTRE LINE", "HOLE CENTRE"):
            confidence = 65  # Depends on circle detection accuracy

        # Lower confidence for alignment checks
        elif cat in ("DIMENSION ALIGNMENT", "VIEW ALIGNMENT"):
            confidence = 55  # Spatial heuristics

        # Boost confidence if error region has OCR text nearby
        ex = (err.get("x1", 0) + err.get("x2", 0)) / 2
        ey = (err.get("y1", 0) + err.get("y2", 0)) / 2
        nearby_text = 0
        for tr in text_regions:
            tcx = (tr["x1"] + tr["x2"]) / 2
            tcy = (tr["y1"] + tr["y2"]) / 2
            dist = math.sqrt((tcx - ex)**2 + (tcy - ey)**2)
            if dist < min(img_h, img_w) * 0.05:
                nearby_text += 1

        if nearby_text > 2:
            confidence = min(95, confidence + 10)

        # Severity also affects confidence
        if err.get("severity") == "HIGH":
            confidence = min(95, confidence + 5)

        err["confidence"] = confidence

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 9.  BATCH  SUMMARY  DASHBOARD  (Excel export)
# ═══════════════════════════════════════════════════════════════════════════

def generate_batch_summary(all_results, output_path):
    """Generate batch summary as CSV (Excel-compatible).

    Args:
        all_results: List of {filename, pages, total_errors, errors_by_category, ...}
        output_path: Path for output CSV
    """
    with open(output_path, "w", encoding="utf-8") as f:
        # Header
        cat_names = [
            "Dim Alignment", "Centre Line", "View Alignment", "Hole Centre",
            "Tolerance", "Balloon", "Decimal", "Symbol", "Sheet No",
            "Repeated Label", "GD&T", "Title Block", "Line Work",
            "Surface Finish", "Weld", "Thread", "BOM", "Other",
        ]
        f.write("File,Pages,Total Errors,HIGH,MEDIUM,LOW,")
        f.write(",".join(cat_names))
        f.write(",Standard Detected\n")

        # Map category names to CSV column match strings
        cat_keys = [
            "DIMENSION ALIGNMENT", "CENTRE LINE", "VIEW ALIGNMENT", "HOLE CENTRE",
            "TOLERANCE", "BALLOON", "DECIMAL NOTATION", "SYMBOL NOTATION",
            "SHEET NUMBER", "REPEATED LABEL", "GD&T", "TITLE BLOCK", "LINE WORK",
            "SURFACE FINISH", "WELD", "THREAD", "BOM CROSS",
        ]

        for result in all_results:
            fname = result["filename"].replace(",", " ")
            cats = result.get("errors_by_category", {})
            sevs = result.get("severity_counts", {"HIGH": 0, "MEDIUM": 0, "LOW": 0})

            f.write(f'"{fname}",{result.get("pages", 1)},{result["total_errors"]},')
            f.write(f'{sevs.get("HIGH", 0)},{sevs.get("MEDIUM", 0)},{sevs.get("LOW", 0)},')

            # Category counts
            matched_keys = set()
            for ck in cat_keys:
                count = sum(v for k, v in cats.items() if ck in k.upper())
                f.write(f"{count},")
                for k in cats:
                    if ck in k.upper():
                        matched_keys.add(k)

            # Other (unmatched categories)
            other = sum(v for k, v in cats.items() if k not in matched_keys)
            f.write(f'{other},')
            f.write(f'{result.get("standard", "N/A")}\n')

    return output_path


# ═══════════════════════════════════════════════════════════════════════════
# 10.  CUSTOM  RULE  BUILDER
# ═══════════════════════════════════════════════════════════════════════════

DEFAULT_CUSTOM_RULES = {
    "rules": [
        {
            "id": "CR1",
            "name": "Company name in title block",
            "enabled": False,
            "type": "title_block_contains",
            "keyword": "YOUR COMPANY NAME",
            "severity": "HIGH",
            "description": "Company name not found in title block",
        },
        {
            "id": "CR2",
            "name": "Minimum text height",
            "enabled": True,
            "type": "min_text_height_ratio",
            "value": 0.004,
            "severity": "LOW",
            "description": "Text too small to read",
        },
        {
            "id": "CR3",
            "name": "Maximum errors per page",
            "enabled": False,
            "type": "max_errors_per_page",
            "value": 50,
            "severity": "HIGH",
            "description": "Too many errors on single page - drawing may need redraft",
        },
        {
            "id": "CR4",
            "name": "Required text in drawing",
            "enabled": False,
            "type": "drawing_must_contain",
            "keyword": "CONFIDENTIAL",
            "severity": "MEDIUM",
            "description": "Required text not found anywhere on drawing",
        },
    ]
}


def load_custom_rules(rules_path=None):
    """Load custom rules from JSON file."""
    if rules_path is None:
        rules_path = Path(__file__).parent / "custom_rules.json"

    if rules_path.exists():
        with open(rules_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return DEFAULT_CUSTOM_RULES


def save_default_rules(rules_path=None):
    """Save default custom rules template."""
    if rules_path is None:
        rules_path = Path(__file__).parent / "custom_rules.json"

    with open(rules_path, "w", encoding="utf-8") as f:
        json.dump(DEFAULT_CUSTOM_RULES, f, indent=2)
    return rules_path


def apply_custom_rules(text_regions, title_block_region, errors, img_h, img_w,
                       is_in_region_fn):
    """Apply user-defined custom rules."""
    rules = load_custom_rules()
    custom_errors = []

    for rule in rules.get("rules", []):
        if not rule.get("enabled", False):
            continue

        rule_type = rule.get("type", "")

        if rule_type == "title_block_contains":
            tb_texts = [tr for tr in text_regions
                       if is_in_region_fn(tr, title_block_region)]
            all_tb = " ".join(t["text"].lower() for t in tb_texts)
            keyword = rule.get("keyword", "").lower()
            if keyword and keyword not in all_tb:
                tbx1, tby1, tbx2, tby2 = title_block_region
                custom_errors.append({
                    "error_id": 0,
                    "category": f"CUSTOM: {rule['name']}",
                    "description": rule.get("description", f"'{rule['keyword']}' not found in title block"),
                    "severity": rule.get("severity", "MEDIUM"),
                    "x1": tbx1, "y1": tby1, "x2": tbx2, "y2": tby2,
                    "region": "custom",
                })

        elif rule_type == "drawing_must_contain":
            all_text = " ".join(t["text"].lower() for t in text_regions)
            keyword = rule.get("keyword", "").lower()
            if keyword and keyword not in all_text:
                custom_errors.append({
                    "error_id": 0,
                    "category": f"CUSTOM: {rule['name']}",
                    "description": rule.get("description", f"'{rule['keyword']}' not found on drawing"),
                    "severity": rule.get("severity", "MEDIUM"),
                    "x1": 0, "y1": 0, "x2": img_w, "y2": int(img_h * 0.05),
                    "region": "custom",
                })

        elif rule_type == "max_errors_per_page":
            max_val = rule.get("value", 50)
            if len(errors) > max_val:
                custom_errors.append({
                    "error_id": 0,
                    "category": f"CUSTOM: {rule['name']}",
                    "description": f"{len(errors)} errors found (limit: {max_val}). "
                                   f"Drawing may need complete redraft.",
                    "severity": rule.get("severity", "HIGH"),
                    "x1": 0, "y1": 0, "x2": img_w, "y2": int(img_h * 0.05),
                    "region": "custom",
                })

    return custom_errors


# ═══════════════════════════════════════════════════════════════════════════
# 11.  COMPLIANCE  CERTIFICATE  PDF
# ═══════════════════════════════════════════════════════════════════════════

def generate_compliance_certificate(filename, errors, standard_info,
                                     output_path, company_name="",
                                     checker_name="", page_count=1):
    """Generate a formal Drawing Quality Compliance Certificate as PDF.

    Uses PIL to create the certificate image, then saves as PDF.
    """
    # Certificate dimensions (A4 portrait at 150 DPI)
    cert_w, cert_h = 1240, 1754
    cert = Image.new("RGB", (cert_w, cert_h), (255, 255, 255))
    draw = ImageDraw.Draw(cert)

    # Fonts
    font_paths = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    def get_font(size):
        for fp in font_paths:
            if os.path.exists(fp):
                try:
                    return ImageFont.truetype(fp, size)
                except Exception:
                    pass
        return ImageFont.load_default()

    title_font = get_font(32)
    header_font = get_font(22)
    body_font = get_font(16)
    small_font = get_font(13)

    y = 40

    # Border
    draw.rectangle([20, 20, cert_w - 20, cert_h - 20], outline=(0, 0, 100), width=3)
    draw.rectangle([25, 25, cert_w - 25, cert_h - 25], outline=(0, 0, 100), width=1)

    # Title
    draw.text((cert_w // 2 - 250, y), "DRAWING QUALITY", fill=(0, 0, 100), font=title_font)
    y += 45
    draw.text((cert_w // 2 - 280, y), "COMPLIANCE CERTIFICATE", fill=(0, 0, 100), font=title_font)
    y += 60

    # Line
    draw.line([(60, y), (cert_w - 60, y)], fill=(0, 0, 100), width=2)
    y += 30

    # Details
    total = len(errors)
    high = sum(1 for e in errors if e.get("severity") == "HIGH")
    medium = sum(1 for e in errors if e.get("severity") == "MEDIUM")
    low = sum(1 for e in errors if e.get("severity") == "LOW")

    # Pass/fail
    if high == 0 and medium <= 3:
        status = "PASS"
        status_color = (0, 128, 0)
    elif high <= 2 and medium <= 10:
        status = "CONDITIONAL PASS"
        status_color = (200, 150, 0)
    else:
        status = "FAIL — CORRECTIONS REQUIRED"
        status_color = (200, 0, 0)

    details = [
        ("Drawing File:", filename),
        ("Date of Check:", time.strftime("%Y-%m-%d %H:%M:%S")),
        ("Pages Checked:", str(page_count)),
        ("Standard Detected:", standard_info.get("standard", "N/A")),
        ("Company:", company_name or "N/A"),
        ("Checked By:", checker_name or "Automated System"),
        ("", ""),
        ("RESULT:", status),
    ]

    for label, value in details:
        if label == "RESULT:":
            draw.text((80, y), label, fill=(0, 0, 0), font=header_font)
            draw.text((250, y), value, fill=status_color, font=header_font)
        elif label:
            draw.text((80, y), label, fill=(100, 100, 100), font=body_font)
            draw.text((350, y), value, fill=(0, 0, 0), font=body_font)
        y += 30

    y += 20
    draw.line([(60, y), (cert_w - 60, y)], fill=(0, 0, 100), width=1)
    y += 20

    # Error summary
    draw.text((80, y), "ERROR SUMMARY", fill=(0, 0, 100), font=header_font)
    y += 35

    summary = [
        ("Total Errors:", str(total)),
        ("HIGH Severity:", str(high)),
        ("MEDIUM Severity:", str(medium)),
        ("LOW Severity:", str(low)),
    ]

    colors = [(0,0,0), (200,0,0), (200,150,0), (0,100,200)]
    for (label, value), color in zip(summary, colors):
        draw.text((100, y), label, fill=(100, 100, 100), font=body_font)
        draw.text((350, y), value, fill=color, font=body_font)
        y += 28

    y += 10

    # Error category breakdown
    cats = Counter(e.get("category", "OTHER") for e in errors)
    if cats:
        draw.text((80, y), "ERRORS BY CATEGORY", fill=(0, 0, 100), font=header_font)
        y += 35
        for cat, count in sorted(cats.items(), key=lambda x: -x[1]):
            if y > cert_h - 200:
                draw.text((100, y), "... (see full report for details)", fill=(150, 150, 150), font=small_font)
                break
            draw.text((100, y), f"{cat}:", fill=(100, 100, 100), font=body_font)
            draw.text((500, y), str(count), fill=(0, 0, 0), font=body_font)
            y += 25

    # Footer
    y = cert_h - 120
    draw.line([(60, y), (cert_w - 60, y)], fill=(0, 0, 100), width=1)
    y += 15
    draw.text((80, y), "This certificate was generated automatically by Drawing Checker Tool.",
              fill=(150, 150, 150), font=small_font)
    y += 20
    draw.text((80, y), "Standards: ISO 128, ISO 1101, ISO 2768, ASME Y14.5, ISO 7200",
              fill=(150, 150, 150), font=small_font)
    y += 20
    draw.text((80, y), f"Certificate ID: DC-{time.strftime('%Y%m%d%H%M%S')}",
              fill=(150, 150, 150), font=small_font)

    # Save as PDF
    cert.save(str(output_path), "PDF", resolution=150)
    return output_path


# ═══════════════════════════════════════════════════════════════════════════
# 12.  AUTO-FIX SUGGESTIONS
# ═══════════════════════════════════════════════════════════════════════════

def add_fix_suggestions(errors, text_regions, img_h, img_w):
    """Add actionable fix suggestions to each error."""
    for err in errors:
        cat = err.get("category", "")
        fix = ""

        if "DIMENSION ALIGNMENT" in cat:
            desc = err.get("description", "")
            m = re.search(r"offset ~(\d+)px", desc)
            if m:
                px = int(m.group(1))
                mm_approx = round(px * 25.4 / 200, 1)
                fix = f"Move dimension text ~{mm_approx}mm toward line centre."

        elif "CENTRE LINE" in cat:
            fix = "Add centre lines (horizontal + vertical) through the circle centre."

        elif "VIEW ALIGNMENT" in cat:
            fix = "Align views by matching horizontal/vertical projection lines."

        elif "HOLE CENTRE" in cat:
            fix = "Pick hole dimension from the hole centre point, not the edge."

        elif "TOLERANCE" in cat and "general" in err.get("description", "").lower():
            fix = "Add a general tolerance note (e.g., 'ISO 2768-mK') in the title block."
        elif "TOLERANCE" in cat:
            fix = "Add tolerance annotations to critical dimensions (e.g., ±0.05)."

        elif "BALLOON" in cat and "gap" in err.get("description", "").lower():
            fix = "Add missing balloon numbers to maintain sequential order."
        elif "BALLOON" in cat:
            fix = "Ensure each balloon has a unique number and leader line."

        elif "DECIMAL NOTATION" in cat and "separator" in err.get("description", "").lower():
            fix = "Standardise all dimensions to use either '.' or ',' — not both."
        elif "DECIMAL NOTATION" in cat:
            fix = "Add trailing zeros to match the most common decimal format."

        elif "SYMBOL NOTATION" in cat and "diameter" in err.get("description", "").lower():
            fix = "Replace all 'DIA' text with 'Ø' symbol (or vice versa) for consistency."
        elif "SYMBOL NOTATION" in cat:
            fix = "Use '×' (multiplication sign) instead of letter 'x'."

        elif "SHEET NUMBER" in cat:
            fix = "Add 'Sheet X of Y' to the title block."

        elif "REPEATED LABEL" in cat:
            fix = "Remove duplicate label or rename to make each label unique."

        elif "TITLE BLOCK" in cat:
            field = ""
            desc = err.get("description", "").lower()
            if "number" in desc: field = "drawing number"
            elif "revision" in desc: field = "revision"
            elif "scale" in desc: field = "scale"
            elif "date" in desc: field = "date"
            elif "material" in desc: field = "material"
            elif "projection" in desc: field = "projection symbol (1st/3rd angle)"
            elif "tolerance" in desc: field = "general tolerance note"
            if field:
                fix = f"Add {field} to the title block."

        elif "GD&T" in cat:
            if "datum" in err.get("description", "").lower():
                fix = "Add the missing datum label(s) to the drawing."
            else:
                fix = "Complete the feature control frame: symbol | tolerance | datum."

        elif "SURFACE FINISH" in cat:
            fix = "Verify Ra value is correct and consistent with other surface callouts."

        elif "WELD" in cat:
            fix = "Add weld size to the weld symbol annotation."

        elif "THREAD" in cat:
            fix = "Verify thread size is a standard ISO metric value."

        elif "LINE WORK" in cat:
            fix = "Close the line gap — ensure lines meet cleanly at intersections."

        if fix:
            err["fix_suggestion"] = fix

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 13.  SEVERITY THRESHOLD CONFIG
# ═══════════════════════════════════════════════════════════════════════════

def load_config():
    """Load tool configuration from config.json."""
    config_path = Path(__file__).parent / "config.json"
    defaults = {
        "min_severity": "LOW",         # LOW, MEDIUM, or HIGH
        "dark_mode": False,
        "languages": ["en"],
        "email": {
            "enabled": False,
            "smtp_server": "smtp.gmail.com",
            "smtp_port": 587,
            "sender": "",
            "password": "",
            "recipients": [],
        },
    }
    if config_path.exists():
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                user_cfg = json.load(f)
            defaults.update(user_cfg)
        except Exception:
            pass
    return defaults


def save_default_config():
    """Save default config.json if it doesn't exist."""
    config_path = Path(__file__).parent / "config.json"
    if not config_path.exists():
        cfg = load_config()
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
    return config_path


def filter_by_severity(errors, min_severity="LOW"):
    """Filter errors by minimum severity level."""
    levels = {"LOW": 0, "MEDIUM": 1, "HIGH": 2}
    min_level = levels.get(min_severity.upper(), 0)
    return [e for e in errors if levels.get(e.get("severity", "LOW"), 0) >= min_level]


# ═══════════════════════════════════════════════════════════════════════════
# 14.  ERROR HEATMAP
# ═══════════════════════════════════════════════════════════════════════════

def generate_heatmap(img, errors):
    """Generate an error density heatmap overlay.

    Returns PIL Image with heatmap blended onto the drawing.
    """
    h, w = img.shape[:2]
    heat = np.zeros((h, w), dtype=np.float32)

    for err in errors:
        x1 = max(0, err.get("x1", 0))
        y1 = max(0, err.get("y1", 0))
        x2 = min(w, err.get("x2", 0))
        y2 = min(h, err.get("y2", 0))
        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2

        sev_weight = {"HIGH": 3.0, "MEDIUM": 2.0, "LOW": 1.0}
        weight = sev_weight.get(err.get("severity", "LOW"), 1.0)

        # Gaussian blob at error location
        radius = max(50, int(min(h, w) * 0.05))
        y_coords, x_coords = np.ogrid[max(0,cy-radius):min(h,cy+radius),
                                        max(0,cx-radius):min(w,cx+radius)]
        dist = ((x_coords - cx)**2 + (y_coords - cy)**2).astype(np.float32)
        blob = weight * np.exp(-dist / (2 * (radius / 2.5)**2))
        heat[max(0,cy-radius):min(h,cy+radius),
             max(0,cx-radius):min(w,cx+radius)] += blob

    # Normalize and apply colormap
    if heat.max() > 0:
        heat = (heat / heat.max() * 255).astype(np.uint8)
    else:
        heat = np.zeros((h, w), dtype=np.uint8)

    heatmap_color = cv2.applyColorMap(heat, cv2.COLORMAP_JET)

    # Blend with original
    alpha = 0.35
    blended = cv2.addWeighted(img, 1 - alpha, heatmap_color, alpha, 0)

    # Convert to PIL
    rgb = cv2.cvtColor(blended, cv2.COLOR_BGR2RGB)
    return Image.fromarray(rgb)


# ═══════════════════════════════════════════════════════════════════════════
# 15.  DRAWING SCORE (0-100)
# ═══════════════════════════════════════════════════════════════════════════

def calculate_drawing_score(errors):
    """Calculate a quality score from 0-100 for the drawing.

    Scoring:
      Start at 100, deduct points per error.
      HIGH = -5 points, MEDIUM = -2 points, LOW = -1 point.
      Minimum score is 0.
    """
    score = 100
    for err in errors:
        sev = err.get("severity", "LOW")
        if sev == "HIGH":
            score -= 5
        elif sev == "MEDIUM":
            score -= 2
        else:
            score -= 1
    return max(0, score)


def get_score_grade(score):
    """Convert numeric score to letter grade."""
    if score >= 90: return "A"
    if score >= 80: return "B"
    if score >= 70: return "C"
    if score >= 60: return "D"
    return "F"


# ═══════════════════════════════════════════════════════════════════════════
# 16.  EMAIL REPORT
# ═══════════════════════════════════════════════════════════════════════════

def send_email_report(subject, body, attachments, config):
    """Send error report via email with attachments."""
    email_cfg = config.get("email", {})
    if not email_cfg.get("enabled"):
        return False

    sender = email_cfg.get("sender", "")
    password = email_cfg.get("password", "")
    recipients = email_cfg.get("recipients", [])
    smtp_server = email_cfg.get("smtp_server", "smtp.gmail.com")
    smtp_port = email_cfg.get("smtp_port", 587)

    if not sender or not recipients:
        return False

    try:
        msg = MIMEMultipart()
        msg["From"] = sender
        msg["To"] = ", ".join(recipients)
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        for filepath in attachments:
            if Path(filepath).exists():
                part = MIMEBase("application", "octet-stream")
                with open(filepath, "rb") as f:
                    part.set_payload(f.read())
                encoders.encode_base64(part)
                part.add_header("Content-Disposition",
                                f"attachment; filename={Path(filepath).name}")
                msg.attach(part)

        server = smtplib.SMTP(smtp_server, smtp_port)
        server.starttls()
        server.login(sender, password)
        server.sendmail(sender, recipients, msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print(f"      [WARN] Email failed: {e}")
        return False


# ═══════════════════════════════════════════════════════════════════════════
# 17.  MULTI-LANGUAGE OCR CONFIG
# ═══════════════════════════════════════════════════════════════════════════

LANGUAGE_MAP = {
    "en": "English",
    "de": "German",
    "ja": "Japanese",
    "zh": "Chinese",
    "ko": "Korean",
    "fr": "French",
    "es": "Spanish",
    "it": "Italian",
    "pt": "Portuguese",
    "ru": "Russian",
    "ar": "Arabic",
    "hi": "Hindi",
}


def get_ocr_languages(config=None):
    """Get list of OCR languages from config."""
    if config is None:
        config = load_config()
    langs = config.get("languages", ["en"])
    return [l for l in langs if l in LANGUAGE_MAP]


# ═══════════════════════════════════════════════════════════════════════════
# 18.  DARK MODE / LIGHT MODE OVERLAY
# ═══════════════════════════════════════════════════════════════════════════

def apply_dark_mode(pil_image):
    """Invert image colors for dark-mode PDF output."""
    import numpy as np
    arr = np.array(pil_image)
    inverted = 255 - arr
    return Image.fromarray(inverted)


# ═══════════════════════════════════════════════════════════════════════════
# 19.  QR CODE ON CERTIFICATE
# ═══════════════════════════════════════════════════════════════════════════

def generate_qr_code(data, size=150):
    """Generate a QR code image. Falls back to text if qrcode lib not installed."""
    try:
        import qrcode
        qr = qrcode.make(data)
        return qr.resize((size, size))
    except ImportError:
        # Fallback: create a simple placeholder
        img = Image.new("RGB", (size, size), (255, 255, 255))
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, size-1, size-1], outline=(0, 0, 0), width=2)
        draw.text((10, size//2 - 10), "QR: install\nqrcode lib", fill=(100, 100, 100))
        return img


# ═══════════════════════════════════════════════════════════════════════════
# 20.  SMART ANNOTATION GROUPING
# ═══════════════════════════════════════════════════════════════════════════

def group_related_errors(errors, img_h, img_w):
    """Group errors that are close together into clusters."""
    if len(errors) < 2:
        return errors

    proximity = min(img_h, img_w) * 0.08
    groups = []
    used = set()

    for i, err in enumerate(errors):
        if i in used:
            continue
        group = [err]
        used.add(i)
        cx_i = (err.get("x1", 0) + err.get("x2", 0)) / 2
        cy_i = (err.get("y1", 0) + err.get("y2", 0)) / 2

        for j, other in enumerate(errors):
            if j in used:
                continue
            cx_j = (other.get("x1", 0) + other.get("x2", 0)) / 2
            cy_j = (other.get("y1", 0) + other.get("y2", 0)) / 2
            dist = math.sqrt((cx_i - cx_j)**2 + (cy_i - cy_j)**2)
            if dist < proximity:
                group.append(other)
                used.add(j)

        if len(group) > 1:
            # Add group info to each error
            group_id = len(groups) + 1
            for e in group:
                e["error_group"] = group_id
                e["group_size"] = len(group)
        groups.append(group)

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 21.  DRAWING TEMPLATE VALIDATOR
# ═══════════════════════════════════════════════════════════════════════════

def validate_against_template(img_new, template_path):
    """Compare a drawing against a golden template for layout consistency."""
    if not Path(template_path).exists():
        return []

    template = cv2.imread(str(template_path))
    if template is None:
        return []

    errors = []
    h_new, w_new = img_new.shape[:2]
    h_tpl, w_tpl = template.shape[:2]

    # Resize template to match
    template_resized = cv2.resize(template, (w_new, h_new))

    # Compare structure using SSIM-like approach
    gray_new = cv2.cvtColor(img_new, cv2.COLOR_BGR2GRAY)
    gray_tpl = cv2.cvtColor(template_resized, cv2.COLOR_BGR2GRAY)

    diff = cv2.absdiff(gray_new, gray_tpl)
    _, thresh = cv2.threshold(diff, 50, 255, cv2.THRESH_BINARY)

    # Check key areas: title block area (bottom-right 40% x 25%)
    tb_region = thresh[int(h_new*0.75):, int(w_new*0.6):]
    tb_diff_pct = np.sum(tb_region > 0) / max(tb_region.size, 1) * 100

    if tb_diff_pct > 30:
        errors.append({
            "error_id": 0,
            "category": "TEMPLATE MISMATCH",
            "description": f"Title block layout differs {tb_diff_pct:.0f}% from template. "
                           f"Check formatting matches company standard.",
            "severity": "MEDIUM",
            "x1": int(w_new * 0.6), "y1": int(h_new * 0.75),
            "x2": w_new, "y2": h_new,
            "region": "template",
        })

    # Check border area
    border_region = thresh[:int(h_new*0.05), :]
    border_diff = np.sum(border_region > 0) / max(border_region.size, 1) * 100
    if border_diff > 40:
        errors.append({
            "error_id": 0,
            "category": "TEMPLATE MISMATCH",
            "description": f"Drawing border differs {border_diff:.0f}% from template.",
            "severity": "LOW",
            "x1": 0, "y1": 0, "x2": w_new, "y2": int(h_new * 0.05),
            "region": "template",
        })

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 22.  REVISION TRACKER WITH CHANGELOG
# ═══════════════════════════════════════════════════════════════════════════

def generate_revision_changelog(old_img, new_img, old_name, new_name,
                                 old_texts=None, new_texts=None):
    """Generate detailed revision changelog between two drawing versions."""
    diff_img, changes, diff_pct = compare_drawings(old_img, new_img)

    changelog = {
        "old_drawing": old_name,
        "new_drawing": new_name,
        "date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "overall_change_percent": diff_pct,
        "total_regions_changed": len(changes),
        "added": sum(1 for c in changes if c["type"] == "ADDED"),
        "removed": sum(1 for c in changes if c["type"] == "REMOVED"),
        "modified": sum(1 for c in changes if c["type"] == "MODIFIED"),
        "changes": changes,
    }

    # Text-based comparison if OCR data available
    if old_texts and new_texts:
        old_set = set(t["text"].strip().lower() for t in old_texts if len(t["text"]) > 2)
        new_set = set(t["text"].strip().lower() for t in new_texts if len(t["text"]) > 2)
        changelog["text_added"] = sorted(new_set - old_set)[:20]
        changelog["text_removed"] = sorted(old_set - new_set)[:20]

    return diff_img, changelog


# ═══════════════════════════════════════════════════════════════════════════
# 23.  FAI REPORT GENERATOR (AS9102 FORMAT)
# ═══════════════════════════════════════════════════════════════════════════

def generate_fai_report(dimensions, filename, output_path, part_number="",
                         revision="", inspector=""):
    """Generate First Article Inspection report from extracted dimensions.

    Follows AS9102 Form 3 (Characteristic Accountability) format.
    Output: CSV (Excel-compatible) with columns matching AS9102.
    """
    with open(output_path, "w", encoding="utf-8") as f:
        # Header
        f.write("FIRST ARTICLE INSPECTION REPORT (AS9102 Form 3)\n")
        f.write(f"Part Number:,{part_number}\n")
        f.write(f"Revision:,{revision}\n")
        f.write(f"Drawing:,{filename}\n")
        f.write(f"Inspector:,{inspector or 'Automated'}\n")
        f.write(f"Date:,{time.strftime('%Y-%m-%d')}\n")
        f.write("\n")

        # AS9102 Form 3 columns
        f.write("Char #,Reference,Requirement,Tolerance,Unit,Is Diameter,"
                "Actual,Status,Notes\n")

        for i, d in enumerate(dimensions, 1):
            req = d["value"]
            tol = d.get("tolerance", "")
            unit = d.get("unit", "mm")
            is_dia = "Yes" if d.get("is_diameter") else "No"
            page = d.get("page", 1)

            f.write(f'{i},Page {page},"{req}","{tol}",{unit},{is_dia},,PENDING,\n')

    return output_path


# ═══════════════════════════════════════════════════════════════════════════
# 24.  3D TO 2D CROSS-CHECK
# ═══════════════════════════════════════════════════════════════════════════

def cross_check_3d_2d(step_path, dimensions_2d):
    """Compare 3D model dimensions against 2D drawing dimensions.

    Returns list of mismatches.
    """
    mismatches = []

    try:
        import trimesh
        mesh = trimesh.load(str(step_path))
        bounds = mesh.bounds  # [[min_x,min_y,min_z],[max_x,max_y,max_z]]
        extents = mesh.extents  # [dx, dy, dz]

        # Extract key 3D dimensions
        dims_3d = {
            "length": round(float(extents[0]), 2),
            "width": round(float(extents[1]), 2),
            "height": round(float(extents[2]), 2),
        }

        # Compare against 2D dimensions
        vals_2d = sorted(set(d["value"] for d in dimensions_2d), reverse=True)
        vals_3d = sorted(dims_3d.values(), reverse=True)

        # Check if overall dimensions match
        for name, val_3d in zip(["length", "width", "height"], vals_3d):
            closest = min(vals_2d, key=lambda v: abs(v - val_3d)) if vals_2d else None
            if closest is not None:
                diff = abs(closest - val_3d)
                if diff > 0.5:  # More than 0.5mm mismatch
                    mismatches.append({
                        "dimension": name,
                        "value_3d": val_3d,
                        "closest_2d": closest,
                        "difference": round(diff, 2),
                    })

    except ImportError:
        pass
    except Exception as e:
        mismatches.append({"error": str(e)})

    return mismatches


# ═══════════════════════════════════════════════════════════════════════════
# 25.  ANNOTATION LAYER EXPORT
# ═══════════════════════════════════════════════════════════════════════════

def export_annotation_layer(errors, img_h, img_w, output_path):
    """Export error annotations as a transparent PNG overlay layer.

    This can be placed on top of the original drawing in any viewer.
    """
    overlay = Image.new("RGBA", (img_w, img_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    severity_colors = {
        "HIGH": (220, 40, 40, 120),
        "MEDIUM": (230, 150, 0, 100),
        "LOW": (30, 120, 220, 80),
    }

    for err in errors:
        color = severity_colors.get(err.get("severity", "LOW"), (100, 100, 100, 80))
        x1 = max(0, err.get("x1", 0))
        y1 = max(0, err.get("y1", 0))
        x2 = min(img_w, err.get("x2", 0))
        y2 = min(img_h, err.get("y2", 0))

        draw.rectangle([x1, y1, x2, y2], fill=color, outline=color[:3] + (200,), width=2)

    overlay.save(str(output_path), "PNG")
    return output_path


# ═══════════════════════════════════════════════════════════════════════════
# 26.  API / CLI MODE
# ═══════════════════════════════════════════════════════════════════════════

def format_results_json(errors, filename, score, standard_info, dimensions):
    """Format all results as a JSON-serializable dict for API/CLI output."""
    return {
        "filename": str(filename),
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "score": score,
        "grade": get_score_grade(score),
        "standard_detected": standard_info.get("standard", "N/A"),
        "total_errors": len(errors),
        "severity_counts": {
            "HIGH": sum(1 for e in errors if e.get("severity") == "HIGH"),
            "MEDIUM": sum(1 for e in errors if e.get("severity") == "MEDIUM"),
            "LOW": sum(1 for e in errors if e.get("severity") == "LOW"),
        },
        "errors": [
            {
                "id": int(e.get("error_id", 0)),
                "category": str(e.get("category", "")),
                "severity": str(e.get("severity", "")),
                "description": str(e.get("description", "")),
                "fix_suggestion": str(e.get("fix_suggestion", "")),
                "confidence": int(e.get("confidence", 50)),
                "group": int(e.get("error_group", 0)),
            }
            for e in errors
        ],
        "dimensions_count": len(dimensions),
    }


# ═══════════════════════════════════════════════════════════════════════════
# 27.  DUPLICATE DRAWING DETECTION
# ═══════════════════════════════════════════════════════════════════════════

def compute_drawing_fingerprint(img):
    """Compute a perceptual hash fingerprint for a drawing image."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (64, 64))
    mean_val = np.mean(resized)
    binary = (resized > mean_val).astype(np.uint8)
    return hashlib.md5(binary.tobytes()).hexdigest()


def detect_duplicates(file_fingerprints):
    """Find duplicate drawings from a dict of {filename: fingerprint}.

    Returns list of duplicate groups.
    """
    fp_to_files = defaultdict(list)
    for fname, fp in file_fingerprints.items():
        fp_to_files[fp].append(fname)

    duplicates = []
    for fp, files in fp_to_files.items():
        if len(files) > 1:
            duplicates.append(files)

    return duplicates


# ═══════════════════════════════════════════════════════════════════════════
# 28.  SCALE VERIFICATION
# ═══════════════════════════════════════════════════════════════════════════

def verify_scale(text_regions, lines, title_block_region, img_h, img_w,
                 is_in_region_fn, dpi=200):
    """Verify that the drawing scale matches actual measured distances."""
    errors = []

    # Find declared scale from title block
    tb_texts = [tr for tr in text_regions if is_in_region_fn(tr, title_block_region)]
    all_tb = " ".join(t["text"].lower() for t in tb_texts)

    scale_match = re.search(r"(\d+)\s*:\s*(\d+)", all_tb)
    if not scale_match:
        return errors  # No scale found, skip verification

    scale_num = int(scale_match.group(1))
    scale_den = int(scale_match.group(2))
    if scale_den == 0:
        return errors
    declared_scale = scale_num / scale_den

    # Find dimension annotations with their line lengths
    # Compare declared dimension value vs measured pixel distance
    dim_pattern = re.compile(r"^(\d+\.?\d*)\s*(mm)?$", re.IGNORECASE)
    body_texts = [tr for tr in text_regions if not is_in_region_fn(tr, title_block_region)]

    for tr in body_texts:
        m = dim_pattern.match(tr["text"].strip())
        if not m:
            continue

        dim_value = float(m.group(1))
        if dim_value <= 0 or dim_value > 50000:
            continue

        tcx = (tr["x1"] + tr["x2"]) / 2
        tcy = (tr["y1"] + tr["y2"]) / 2

        # Find nearest horizontal or vertical line
        nearest_line_len = None
        for line in lines:
            x1, y1, x2, y2 = line[0]
            mx, my = (x1 + x2) / 2, (y1 + y2) / 2
            dist = math.sqrt((tcx - mx)**2 + (tcy - my)**2)
            if dist < img_w * 0.1:
                px_len = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)
                if nearest_line_len is None or dist < img_w * 0.05:
                    nearest_line_len = px_len
                    break

        if nearest_line_len and nearest_line_len > 20:
            # Convert pixel length to mm at declared scale
            mm_per_px = 25.4 / dpi
            measured_mm = nearest_line_len * mm_per_px * scale_den / scale_num
            tolerance = dim_value * 0.15  # 15% tolerance

            if abs(measured_mm - dim_value) > tolerance and dim_value > 5:
                errors.append({
                    "error_id": 0,
                    "category": "SCALE VERIFICATION",
                    "description": f"Dimension {dim_value}mm: measured ~{measured_mm:.0f}mm "
                                   f"at scale {scale_num}:{scale_den}. "
                                   f"Possible scale mismatch.",
                    "severity": "MEDIUM",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "scale",
                })
                if len(errors) >= 3:
                    break

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 29.  NATURAL LANGUAGE ERROR DESCRIPTIONS
# ═══════════════════════════════════════════════════════════════════════════

def enhance_descriptions(errors, img_h, img_w):
    """Replace technical descriptions with natural language equivalents."""
    for err in errors:
        cat = err.get("category", "")
        desc = err.get("description", "")

        # Determine location in human terms
        cx = (err.get("x1", 0) + err.get("x2", 0)) / 2
        cy = (err.get("y1", 0) + err.get("y2", 0)) / 2

        if cy < img_h * 0.33:
            v_loc = "top"
        elif cy < img_h * 0.66:
            v_loc = "middle"
        else:
            v_loc = "bottom"

        if cx < img_w * 0.33:
            h_loc = "left"
        elif cx < img_w * 0.66:
            h_loc = "centre"
        else:
            h_loc = "right"

        location = f"{v_loc}-{h_loc} area"
        err["location_desc"] = location

        # Build natural language description
        nl = desc
        if "DIMENSION ALIGNMENT" in cat and "offset" in desc:
            m = re.search(r"'([^']+)'.*offset ~(\d+)px", desc)
            if m:
                nl = (f"The dimension '{m.group(1)}' in the {location} is not "
                      f"centred on its dimension line. It needs to be shifted "
                      f"to sit evenly between the two arrows.")

        elif "CENTRE LINE" in cat and "centre lines" in desc.lower():
            nl = (f"A circular feature in the {location} is missing centre "
                  f"lines. Every hole, shaft, or arc needs a horizontal and "
                  f"vertical centre line through its middle.")

        elif "SHEET NUMBER" in cat:
            nl = (f"No sheet number was found on this drawing. Add something "
                  f"like 'Sheet 1 of 1' to the title block.")

        elif "TITLE BLOCK" in cat:
            nl = f"The title block in the {location} is missing required information: {desc.split('(')[0].strip()}"

        err["natural_description"] = nl

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# 30.  AUDIT TRAIL
# ═══════════════════════════════════════════════════════════════════════════

def log_audit_entry(filename, errors, score, standard, output_dir):
    """Append an audit trail entry to the audit log."""
    audit_path = Path(output_dir).parent / "audit_log.json"

    entry = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "file": str(filename),
        "total_errors": len(errors),
        "high": sum(1 for e in errors if e.get("severity") == "HIGH"),
        "medium": sum(1 for e in errors if e.get("severity") == "MEDIUM"),
        "low": sum(1 for e in errors if e.get("severity") == "LOW"),
        "score": score,
        "grade": get_score_grade(score),
        "standard": standard,
        "checker": "Automated System",
    }

    # Load existing or create new
    log = []
    if audit_path.exists():
        try:
            with open(audit_path, "r", encoding="utf-8") as f:
                log = json.load(f)
        except Exception:
            log = []

    log.append(entry)

    with open(audit_path, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2, ensure_ascii=False)

    return audit_path
