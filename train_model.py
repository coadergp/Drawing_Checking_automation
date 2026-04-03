"""
Training Pipeline for Drawing Checking Automation
===================================================
Extracts error patterns from annotated training drawings (Commented Sheets)
and builds a feature-based model for detecting errors in new drawings.

Usage:
    python train_model.py

Reads from:  Training_Data/No_Error_Reference/*.pdf  (annotated commented sheets)
             Training_Data/E1_*/ through E10_*/       (error-specific samples)
Writes to:   trained_model/model.json                 (learned feature database)
"""

import os
import sys
import re
import json
import math
import time
from pathlib import Path
from collections import defaultdict

# ── Safe imports ─────────────────────────────────────────────────────────
try:
    import numpy as np
except ImportError:
    print("ERROR: numpy not installed. Run: pip install numpy")
    sys.exit(1)

try:
    import cv2
except ImportError:
    print("ERROR: OpenCV not installed. Run: pip install opencv-python")
    sys.exit(1)

try:
    import fitz
except ImportError:
    print("ERROR: PyMuPDF not installed. Run: pip install PyMuPDF")
    sys.exit(1)

try:
    import easyocr
except ImportError:
    print("ERROR: EasyOCR not installed. Run: pip install easyocr")
    sys.exit(1)

try:
    import certifi
    os.environ["SSL_CERT_FILE"] = certifi.where()
    os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
except ImportError:
    pass


# ── Configuration ────────────────────────────────────────────────────────
SCRIPT_DIR = Path(__file__).parent
TRAINING_DIR = SCRIPT_DIR / "Training_Data"
MODEL_DIR = SCRIPT_DIR / "trained_model"
DPI = 200

OCR_READER = None

def get_ocr_reader():
    global OCR_READER
    if OCR_READER is None:
        print("  Loading OCR engine...")
        OCR_READER = easyocr.Reader(["en"], gpu=False, verbose=False)
        print("  [OK] OCR engine ready")
    return OCR_READER


# ── Error code mapping ───────────────────────────────────────────────────
ERROR_CODES = {
    "E1": "Dimension not centre aligned",
    "E2": "Dimensioned arrow interference",
    "E3": "Views projection are not aligned",
    "E4": "Hole centre dimensions are not picked at hole centre",
    "E5": "No decimal numbers in tolerance value",
    "E6": "Bubble Case",
    "E7": "Decimal Case",
    "E8": "Delimiter Case",
    "E9": "Sheet Number Missing Case",
    "E10": "Name Repeated Case",
}


# ── Feature Extraction ──────────────────────────────────────────────────

def pdf_page_to_cv2(pdf_path, page_num):
    doc = fitz.open(str(pdf_path))
    page = doc[page_num]
    pix = page.get_pixmap(dpi=DPI)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    doc.close()
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)


def extract_annotations(pdf_path):
    """Extract error annotations from a commented sheet PDF."""
    doc = fitz.open(str(pdf_path))
    all_annotations = []

    for page_idx in range(doc.page_count):
        page = doc[page_idx]
        page_rect = page.rect
        pw, ph = page_rect.width, page_rect.height

        annots = list(page.annots()) if page.annots() else []
        for annot in annots:
            content = annot.info.get("content", "").strip()
            if not content:
                continue

            rect = annot.rect
            # Parse error codes from content (e.g., "E1", "E1, E5", "E7, E8")
            codes = [c.strip() for c in re.split(r"[,\s]+", content) if re.match(r"E\d+", c.strip())]

            if codes:
                # Normalize rect to image coordinates at our DPI
                scale = DPI / 72.0  # PDF points to pixels
                all_annotations.append({
                    "page": page_idx,
                    "codes": codes,
                    "rect": {
                        "x1": int(rect.x0 * scale),
                        "y1": int(rect.y0 * scale),
                        "x2": int(rect.x1 * scale),
                        "y2": int(rect.y1 * scale),
                    },
                    "content": content,
                })

    doc.close()
    return all_annotations


def extract_region_features(img, rect, text_regions=None):
    """Extract visual and text features from a region of the drawing."""
    h, w = img.shape[:2]
    x1 = max(0, rect["x1"])
    y1 = max(0, rect["y1"])
    x2 = min(w, rect["x2"])
    y2 = min(h, rect["y2"])

    if x2 - x1 < 5 or y2 - y1 < 5:
        return None

    roi = img[y1:y2, x1:x2]
    gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    roi_h, roi_w = gray_roi.shape

    # ── Visual features ──
    # 1. Edge density
    edges = cv2.Canny(gray_roi, 50, 150)
    edge_density = np.sum(edges > 0) / max(1, roi_h * roi_w)

    # 2. Line detection in region
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=30,
                             minLineLength=max(10, roi_w // 10), maxLineGap=5)
    num_lines = len(lines) if lines is not None else 0

    # Line orientations
    h_lines = 0
    v_lines = 0
    d_lines = 0
    line_lengths = []
    if lines is not None:
        for line in lines:
            lx1, ly1, lx2, ly2 = line[0]
            length = math.sqrt((lx2 - lx1) ** 2 + (ly2 - ly1) ** 2)
            line_lengths.append(length)
            angle = math.degrees(math.atan2(abs(ly2 - ly1), abs(lx2 - lx1)))
            if angle < 10:
                h_lines += 1
            elif angle > 80:
                v_lines += 1
            else:
                d_lines += 1

    # 3. Circle detection
    gray_blur = cv2.GaussianBlur(gray_roi, (5, 5), 1)
    circles = cv2.HoughCircles(gray_blur, cv2.HOUGH_GRADIENT, dp=1.2,
                                minDist=max(10, roi_w // 5),
                                param1=80, param2=30,
                                minRadius=3, maxRadius=min(roi_h, roi_w) // 2)
    num_circles = len(circles[0]) if circles is not None else 0
    circle_radii = list(circles[0][:, 2].astype(float)) if circles is not None else []

    # 4. Contour analysis
    _, thresh = cv2.threshold(gray_roi, 128, 255, cv2.THRESH_BINARY_INV)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    triangular_contours = 0
    for cnt in contours:
        peri = cv2.arcLength(cnt, True)
        if peri < 10:
            continue
        approx = cv2.approxPolyDP(cnt, 0.04 * peri, True)
        if 3 <= len(approx) <= 4:
            triangular_contours += 1

    # 5. Pixel intensity statistics
    mean_intensity = float(np.mean(gray_roi))
    std_intensity = float(np.std(gray_roi))

    # 6. Aspect ratio
    aspect_ratio = roi_w / max(roi_h, 1)

    # ── Text features ──
    region_texts = []
    if text_regions:
        for tr in text_regions:
            tcx = (tr["x1"] + tr["x2"]) / 2
            tcy = (tr["y1"] + tr["y2"]) / 2
            if x1 <= tcx <= x2 and y1 <= tcy <= y2:
                region_texts.append(tr["text"])

    all_region_text = " ".join(region_texts).strip()

    # Text pattern features
    has_dimensions = bool(re.search(r"\d+\.?\d*\s*(mm|cm|m)?", all_region_text))
    has_tolerance = bool(re.search(r"[±]\s*\d|[+]\s*/?\s*-\s*\d", all_region_text))
    has_diameter = bool(re.search(r"[Øø⌀]|dia", all_region_text, re.IGNORECASE))
    has_view_label = bool(re.search(r"(view|section|detail)", all_region_text, re.IGNORECASE))
    has_decimal_point = bool(re.search(r"\d+\.\d+", all_region_text))
    has_decimal_comma = bool(re.search(r"\d+,\d+", all_region_text))
    has_sheet_ref = bool(re.search(r"(sheet|sht|sh\d|page)", all_region_text, re.IGNORECASE))

    # Count decimal places in dimensions
    decimal_places = []
    for m in re.findall(r"(\d+\.\d+)", all_region_text):
        decimal_places.append(len(m.split(".")[1]))

    return {
        # Visual
        "edge_density": round(edge_density, 4),
        "num_lines": num_lines,
        "h_lines": h_lines,
        "v_lines": v_lines,
        "d_lines": d_lines,
        "avg_line_length": round(float(np.mean(line_lengths)), 2) if line_lengths else 0,
        "num_circles": num_circles,
        "circle_radii": [round(r, 1) for r in circle_radii[:5]],
        "triangular_contours": triangular_contours,
        "mean_intensity": round(mean_intensity, 2),
        "std_intensity": round(std_intensity, 2),
        "aspect_ratio": round(aspect_ratio, 3),
        "region_width": roi_w,
        "region_height": roi_h,
        # Text
        "text": all_region_text[:200],
        "has_dimensions": has_dimensions,
        "has_tolerance": has_tolerance,
        "has_diameter": has_diameter,
        "has_view_label": has_view_label,
        "has_decimal_point": has_decimal_point,
        "has_decimal_comma": has_decimal_comma,
        "has_sheet_ref": has_sheet_ref,
        "decimal_places": decimal_places,
        "num_text_regions": len(region_texts),
    }


def extract_text_regions(img):
    """Use EasyOCR to extract all text with bounding boxes."""
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    reader = get_ocr_reader()
    results = reader.readtext(rgb, paragraph=False)
    text_regions = []
    for bbox, text, conf in results:
        pts = np.array(bbox, dtype=np.int32)
        text_regions.append({
            "text": text,
            "confidence": conf,
            "x1": int(pts[:, 0].min()),
            "y1": int(pts[:, 1].min()),
            "x2": int(pts[:, 0].max()),
            "y2": int(pts[:, 1].max()),
        })
    return text_regions


# ── Model Building ───────────────────────────────────────────────────────

def compute_error_profiles(all_features):
    """Compute statistical profiles for each error type from training features."""
    profiles = {}

    for error_code, feature_list in all_features.items():
        if not feature_list:
            continue

        profile = {
            "code": error_code,
            "description": ERROR_CODES.get(error_code, "Unknown"),
            "sample_count": len(feature_list),
            "features": {},
        }

        # Compute statistics for numeric features
        numeric_keys = [
            "edge_density", "num_lines", "h_lines", "v_lines", "d_lines",
            "avg_line_length", "num_circles", "triangular_contours",
            "mean_intensity", "std_intensity", "aspect_ratio",
            "region_width", "region_height", "num_text_regions",
        ]

        for key in numeric_keys:
            values = [f[key] for f in feature_list if key in f]
            if values:
                profile["features"][key] = {
                    "mean": round(float(np.mean(values)), 4),
                    "std": round(float(np.std(values)), 4),
                    "min": round(float(np.min(values)), 4),
                    "max": round(float(np.max(values)), 4),
                    "median": round(float(np.median(values)), 4),
                }

        # Boolean feature frequencies
        bool_keys = [
            "has_dimensions", "has_tolerance", "has_diameter",
            "has_view_label", "has_decimal_point", "has_decimal_comma",
            "has_sheet_ref",
        ]

        for key in bool_keys:
            values = [f[key] for f in feature_list if key in f]
            if values:
                profile["features"][key] = {
                    "true_rate": round(sum(values) / len(values), 3),
                }

        # Decimal places distribution
        all_dp = []
        for f in feature_list:
            all_dp.extend(f.get("decimal_places", []))
        if all_dp:
            dp_counts = {}
            for dp in all_dp:
                dp_counts[str(dp)] = dp_counts.get(str(dp), 0) + 1
            profile["features"]["decimal_places_dist"] = dp_counts

        # Sample texts (for pattern learning)
        sample_texts = [f.get("text", "") for f in feature_list if f.get("text")]
        profile["sample_texts"] = sample_texts[:20]

        profiles[error_code] = profile

    return profiles


def compute_detection_thresholds(profiles):
    """Compute optimal detection thresholds from the learned profiles."""
    thresholds = {}

    for code, profile in profiles.items():
        feats = profile["features"]
        thresh = {"code": code}

        if code == "E1":
            # Arrow inverse: look for triangular contours + dimension text
            thresh["min_triangular_contours"] = max(0, feats.get("triangular_contours", {}).get("min", 1) - 1)
            thresh["dimension_required"] = feats.get("has_dimensions", {}).get("true_rate", 0) > 0.5
            thresh["min_lines"] = max(1, int(feats.get("num_lines", {}).get("min", 2) * 0.5))

        elif code == "E2":
            # Arrow interference: arrows overlapping with dimension text
            thresh["min_edge_density"] = max(0.01, feats.get("edge_density", {}).get("min", 0.05) * 0.7)
            thresh["dimension_required"] = feats.get("has_dimensions", {}).get("true_rate", 0) > 0.3
            thresh["min_triangular_contours"] = max(0, feats.get("triangular_contours", {}).get("min", 0))

        elif code == "E3":
            # View alignment: needs view labels or multiple content regions
            thresh["view_label_rate"] = feats.get("has_view_label", {}).get("true_rate", 0)
            thresh["min_lines"] = max(2, int(feats.get("num_lines", {}).get("min", 5) * 0.5))

        elif code == "E4":
            # Hole center: circles + dimension lines
            thresh["min_circles"] = max(0, feats.get("num_circles", {}).get("min", 0))
            thresh["dimension_required"] = feats.get("has_dimensions", {}).get("true_rate", 0) > 0.3
            thresh["diameter_rate"] = feats.get("has_diameter", {}).get("true_rate", 0)

        elif code == "E5":
            # Tolerance: presence of tolerance annotations
            thresh["tolerance_required"] = feats.get("has_tolerance", {}).get("true_rate", 0) > 0.3
            thresh["dimension_required"] = feats.get("has_dimensions", {}).get("true_rate", 0) > 0.3

        elif code == "E6":
            # Bubble: small circles with numbers
            thresh["min_circles"] = max(1, feats.get("num_circles", {}).get("min", 0))
            thresh["typical_circle_radius_min"] = 5
            thresh["typical_circle_radius_max"] = 50

        elif code == "E7":
            # Decimal: mixed decimal notation
            thresh["decimal_point_rate"] = feats.get("has_decimal_point", {}).get("true_rate", 0)
            thresh["decimal_comma_rate"] = feats.get("has_decimal_comma", {}).get("true_rate", 0)
            dp_dist = feats.get("decimal_places_dist", {})
            if dp_dist:
                thresh["expected_decimal_places"] = dp_dist

        elif code == "E8":
            # Delimiter: text pattern issues
            thresh["dimension_rate"] = feats.get("has_dimensions", {}).get("true_rate", 0)
            thresh["delimiter_patterns"] = []
            for txt in profile.get("sample_texts", []):
                if re.search(r"\d+[.,]\d+", txt):
                    thresh["delimiter_patterns"].append(txt[:50])

        elif code == "E9":
            # Sheet number missing
            thresh["sheet_ref_rate"] = feats.get("has_sheet_ref", {}).get("true_rate", 0)

        elif code == "E10":
            # Name repeated
            thresh["view_label_rate"] = feats.get("has_view_label", {}).get("true_rate", 0)

        thresholds[code] = thresh

    return thresholds


# ── Template Extraction ──────────────────────────────────────────────────

def extract_visual_templates(img, annotations, page_idx):
    """Extract small visual templates from annotated error regions."""
    templates = defaultdict(list)
    h, w = img.shape[:2]

    for annot in annotations:
        if annot["page"] != page_idx:
            continue

        rect = annot["rect"]
        # Expand region slightly for context
        margin_x = int((rect["x2"] - rect["x1"]) * 0.2)
        margin_y = int((rect["y2"] - rect["y1"]) * 0.2)

        x1 = max(0, rect["x1"] - margin_x)
        y1 = max(0, rect["y1"] - margin_y)
        x2 = min(w, rect["x2"] + margin_x)
        y2 = min(h, rect["y2"] + margin_y)

        if x2 - x1 < 10 or y2 - y1 < 10:
            continue

        roi = img[y1:y2, x1:x2]
        gray_roi = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)

        # Resize to standard size for template matching
        template_size = (128, 128)
        template = cv2.resize(gray_roi, template_size)

        # Compute histogram as a compact feature
        hist = cv2.calcHist([template], [0], None, [32], [0, 256])
        hist = hist.flatten() / max(hist.sum(), 1)

        # Edge orientation histogram
        edges = cv2.Canny(template, 50, 150)
        sobelx = cv2.Sobel(template, cv2.CV_64F, 1, 0, ksize=3)
        sobely = cv2.Sobel(template, cv2.CV_64F, 0, 1, ksize=3)
        angles = np.arctan2(sobely, sobelx)
        magnitudes = np.sqrt(sobelx ** 2 + sobely ** 2)

        # Bin edges into 8 orientations
        edge_hist = np.zeros(8)
        for i in range(8):
            low = -np.pi + i * np.pi / 4
            high = low + np.pi / 4
            mask = (angles >= low) & (angles < high) & (magnitudes > 20)
            edge_hist[i] = np.sum(mask)
        edge_hist = edge_hist / max(edge_hist.sum(), 1)

        for code in annot["codes"]:
            templates[code].append({
                "intensity_hist": hist.tolist(),
                "edge_orient_hist": edge_hist.tolist(),
                "region_aspect": round((x2 - x1) / max(y2 - y1, 1), 3),
            })

    return templates


# ── Main Training Pipeline ───────────────────────────────────────────────

def main():
    print()
    print("=" * 60)
    print("  DRAWING ERROR MODEL TRAINING")
    print("  Learning from annotated training data")
    print("=" * 60)
    print()

    # Ensure output directory exists
    MODEL_DIR.mkdir(parents=True, exist_ok=True)

    # ── Phase 1: Process annotated commented sheets ──
    ref_dir = TRAINING_DIR / "No_Error_Reference"
    if not ref_dir.exists():
        print("ERROR: Training_Data/No_Error_Reference/ folder not found!")
        sys.exit(1)

    commented_pdfs = sorted(ref_dir.glob("*.pdf"))
    print(f"Found {len(commented_pdfs)} annotated reference PDF(s)")
    print()

    all_features = defaultdict(list)
    all_templates = defaultdict(list)
    all_annotations_data = []
    total_annotations = 0

    for pdf_path in commented_pdfs:
        print(f"  Processing: {pdf_path.name}")

        # Extract annotations
        annotations = extract_annotations(pdf_path)
        total_annotations += len(annotations)
        all_annotations_data.extend([{
            "file": pdf_path.name,
            "page": a["page"],
            "codes": a["codes"],
            "content": a["content"],
            "rect": a["rect"],
        } for a in annotations])

        print(f"    Found {len(annotations)} error annotations")

        # Count by error code
        code_counts = defaultdict(int)
        for a in annotations:
            for c in a["codes"]:
                code_counts[c] += 1
        for code in sorted(code_counts.keys()):
            print(f"      {code}: {code_counts[code]} instance(s)")

        # Process each page
        doc = fitz.open(str(pdf_path))
        for page_idx in range(doc.page_count):
            page_annots = [a for a in annotations if a["page"] == page_idx]
            if not page_annots:
                continue

            print(f"    Page {page_idx + 1}: {len(page_annots)} annotations")

            # Render page
            img = pdf_page_to_cv2(pdf_path, page_idx)
            h, w = img.shape[:2]

            # OCR text extraction
            print(f"      Running OCR...", end=" ", flush=True)
            text_regions = extract_text_regions(img)
            print(f"found {len(text_regions)} text regions")

            # Extract features for each annotation
            for annot in page_annots:
                features = extract_region_features(img, annot["rect"], text_regions)
                if features:
                    for code in annot["codes"]:
                        all_features[code].append(features)

            # Extract visual templates
            page_templates = extract_visual_templates(img, annotations, page_idx)
            for code, tmpls in page_templates.items():
                all_templates[code].extend(tmpls)

        doc.close()
        print()

    # ── Phase 2: Process error-specific training folders ──
    print("Checking error-specific training folders...")
    error_folders = {
        "E1": "E1_Arrow_Inverse",
        "E2": "E2_Center_Aligned",
        "E3": "E3_View_Alignment",
        "E4": "E4_Hole_Center_Alignment",
        "E5": "E5_Tolerance",
        "E6": "E6_Bubble",
        "E7": "E7_Decimal",
        "E8": "E8_Delimiter",
        "E9": "E9_Sheet_Number_Missing",
        "E10": "E10_Name_Repeated",
    }

    for code, folder_name in error_folders.items():
        folder_path = TRAINING_DIR / folder_name
        if not folder_path.exists():
            continue

        files = sorted([f for f in folder_path.iterdir()
                       if f.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg"}])
        if not files:
            continue

        print(f"  {code} ({folder_name}): {len(files)} file(s)")

        for fpath in files:
            if fpath.suffix.lower() == ".pdf":
                doc = fitz.open(str(fpath))
                for pi in range(doc.page_count):
                    img = pdf_page_to_cv2(fpath, pi)
                    h, w = img.shape[:2]
                    text_regions = extract_text_regions(img)
                    # Treat entire drawing as having this error
                    full_rect = {"x1": 0, "y1": 0, "x2": w, "y2": h}
                    features = extract_region_features(img, full_rect, text_regions)
                    if features:
                        all_features[code].append(features)
                doc.close()
            else:
                img = cv2.imread(str(fpath))
                if img is not None:
                    h, w = img.shape[:2]
                    text_regions = extract_text_regions(img)
                    full_rect = {"x1": 0, "y1": 0, "x2": w, "y2": h}
                    features = extract_region_features(img, full_rect, text_regions)
                    if features:
                        all_features[code].append(features)

    # ── Phase 3: Build model ──
    print()
    print("=" * 60)
    print("  BUILDING MODEL")
    print("=" * 60)
    print()

    # Compute statistical profiles
    print("  Computing error profiles...")
    profiles = compute_error_profiles(all_features)

    # Compute detection thresholds
    print("  Computing detection thresholds...")
    thresholds = compute_detection_thresholds(profiles)

    # Aggregate template histograms into average templates
    print("  Aggregating visual templates...")
    avg_templates = {}
    for code, tmpls in all_templates.items():
        if tmpls:
            avg_intensity = np.mean([t["intensity_hist"] for t in tmpls], axis=0).tolist()
            avg_edge = np.mean([t["edge_orient_hist"] for t in tmpls], axis=0).tolist()
            avg_aspect = float(np.mean([t["region_aspect"] for t in tmpls]))
            avg_templates[code] = {
                "avg_intensity_hist": [round(v, 6) for v in avg_intensity],
                "avg_edge_orient_hist": [round(v, 6) for v in avg_edge],
                "avg_region_aspect": round(avg_aspect, 3),
                "num_templates": len(tmpls),
            }

    # ── Phase 4: Save model ──
    model = {
        "version": "1.0",
        "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "training_summary": {
            "total_annotations": total_annotations,
            "total_features": {code: len(feats) for code, feats in all_features.items()},
            "error_codes": ERROR_CODES,
        },
        "profiles": profiles,
        "thresholds": thresholds,
        "templates": avg_templates,
        "annotations": all_annotations_data,
    }

    model_path = MODEL_DIR / "model.json"
    with open(model_path, "w", encoding="utf-8") as f:
        json.dump(model, f, indent=2, ensure_ascii=False)

    print()
    print(f"  Model saved to: {model_path}")
    print()

    # Summary
    print("  TRAINING SUMMARY")
    print("  " + "-" * 40)
    print(f"  Total annotations processed: {total_annotations}")
    for code in sorted(all_features.keys()):
        count = len(all_features[code])
        desc = ERROR_CODES.get(code, "Unknown")
        tmpl_count = len(all_templates.get(code, []))
        print(f"    {code}: {count} feature samples, {tmpl_count} templates  ({desc})")

    print()
    print("=" * 60)
    print("  TRAINING COMPLETE!")
    print(f"  Model ready at: trained_model/model.json")
    print("=" * 60)
    print()

    try:
        input("Press Enter to exit...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
