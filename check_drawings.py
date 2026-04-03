"""
Drawing Checking Automation Tool (Fully Local - No API Key Required)
====================================================================
Analyzes CAD drawings (PDF, PNG, JPG) for errors based on international
drawing standards (ISO 128, ISO 1101, ASME Y14.5, BS 8888, DIN).

Uses OpenCV + EasyOCR locally. No internet or API key needed.

Usage: Double-click run.bat  OR  run: python check_drawings.py
"""

import os
import sys
import re
import time
import math
import ssl
from pathlib import Path

# ── Fix SSL certificate issue on Windows ──────────────────────────────────
# EasyOCR needs to download models on first run; this fixes cert errors.
try:
    import certifi
    os.environ["SSL_CERT_FILE"] = certifi.where()
    os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()
except ImportError:
    pass

# Monkey-patch urllib to use certifi certs (fixes EasyOCR download)
import urllib.request
_orig_HTTPSHandler = urllib.request.HTTPSHandler
try:
    _ctx = ssl.create_default_context(cafile=certifi.where())
    urllib.request.install_opener(
        urllib.request.build_opener(urllib.request.HTTPSHandler(context=_ctx))
    )
except Exception:
    pass

# ── Safe imports with helpful error messages ──────────────────────────────

try:
    import numpy as np
except ImportError:
    print("ERROR: numpy not installed. Run: pip install numpy")
    input("Press Enter to exit...")
    sys.exit(1)

try:
    import cv2
except ImportError:
    print("ERROR: OpenCV not installed. Run: pip install opencv-python")
    input("Press Enter to exit...")
    sys.exit(1)

try:
    import fitz  # PyMuPDF
except ImportError:
    print("ERROR: PyMuPDF not installed. Run: pip install PyMuPDF")
    input("Press Enter to exit...")
    sys.exit(1)

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("ERROR: Pillow not installed. Run: pip install Pillow")
    input("Press Enter to exit...")
    sys.exit(1)

try:
    import easyocr
except ImportError:
    print("ERROR: EasyOCR not installed. Run: pip install easyocr")
    input("Press Enter to exit...")
    sys.exit(1)


# ── Configuration ─────────────────────────────────────────────────────────

import json
from collections import Counter

SCRIPT_DIR = Path(__file__).parent

# Import advanced features module
try:
    import advanced_checks as adv
    HAS_ADVANCED = True
except ImportError:
    HAS_ADVANCED = False
PRIMARY_FOLDER_NAME = "Primary_Drawings"
ERROR_FOLDER_NAME = "Error_Overlay"
DPI = 200
SUPPORTED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif",
                        ".dxf", ".dwg", ".dgn", ".stp", ".step", ".iges", ".igs", ".stl"}
MODEL_PATH = SCRIPT_DIR / "trained_model" / "model.json"
MAX_ERRORS_PER_CHECK = 8  # Cap errors per check to avoid flooding


# ── Trained Model (loaded once on startup if available) ─────────────────

TRAINED_MODEL = None

def load_trained_model():
    """Load the trained model if available."""
    global TRAINED_MODEL
    if MODEL_PATH.exists():
        try:
            with open(MODEL_PATH, "r", encoding="utf-8") as f:
                TRAINED_MODEL = json.load(f)
            n_annots = TRAINED_MODEL.get("training_summary", {}).get("total_annotations", 0)
            print(f"[OK] Trained model loaded ({n_annots} training annotations)")
            return True
        except Exception as e:
            print(f"[WARN] Could not load trained model: {e}")
            return False
    else:
        print("[INFO] No trained model found. Run train.bat to train from your drawings.")
        print("       Detection will use default rule-based checks.\n")
        return False


def get_model_thresholds(error_code):
    """Get learned thresholds for an error code from the trained model."""
    if TRAINED_MODEL is None:
        return None
    return TRAINED_MODEL.get("thresholds", {}).get(error_code)


def get_model_profile(error_code):
    """Get the learned feature profile for an error code."""
    if TRAINED_MODEL is None:
        return None
    return TRAINED_MODEL.get("profiles", {}).get(error_code)


def get_model_template(error_code):
    """Get the learned visual template for an error code."""
    if TRAINED_MODEL is None:
        return None
    return TRAINED_MODEL.get("templates", {}).get(error_code)


def model_match_score(features, error_code):
    """Compute a match score (0-1) between extracted features and the trained
    model profile for a given error code. Higher = more likely this error."""
    profile = get_model_profile(error_code)
    if profile is None or not features:
        return 0.5  # Neutral score when no model

    score = 0.0
    weights = 0.0
    pf = profile.get("features", {})

    # Compare numeric features using z-score proximity
    numeric_keys = [
        "edge_density", "num_lines", "h_lines", "v_lines",
        "num_circles", "triangular_contours", "mean_intensity",
    ]

    for key in numeric_keys:
        if key in features and key in pf:
            stats = pf[key]
            mean = stats.get("mean", 0)
            std = max(stats.get("std", 1), 0.001)
            val = features[key]
            z = abs(val - mean) / std
            # Convert z-score to similarity (0-1)
            sim = max(0, 1 - z / 3)  # Within 3 std devs
            score += sim
            weights += 1

    # Compare boolean features
    bool_keys = [
        "has_dimensions", "has_tolerance", "has_diameter",
        "has_view_label", "has_decimal_point", "has_decimal_comma",
        "has_sheet_ref",
    ]

    for key in bool_keys:
        if key in features and key in pf:
            expected_rate = pf[key].get("true_rate", 0.5)
            actual = 1.0 if features[key] else 0.0
            # Score: how well does the actual value match expected rate
            if expected_rate > 0.7:
                sim = actual  # Should be True
            elif expected_rate < 0.3:
                sim = 1 - actual  # Should be False
            else:
                sim = 0.5  # No strong expectation
            score += sim
            weights += 1

    if weights == 0:
        return 0.5

    return score / weights


# ── OCR Reader (initialized once on first use) ───────────────────────────

OCR_READER = None

def get_ocr_reader():
    """Lazy-load the OCR reader on first call."""
    global OCR_READER
    if OCR_READER is None:
        print("Loading OCR engine (first run downloads ~100MB model)...")
        OCR_READER = easyocr.Reader(["en"], gpu=False, verbose=False)
        print("[OK] OCR engine ready\n")
    return OCR_READER


# ── Drawing Standards Knowledge Base ──────────────────────────────────────

# Common dimension patterns
DIM_PATTERN = re.compile(
    r"(\d+\.?\d*)\s*(mm|cm|m|in|ft|inch|inches|°|deg)?",
    re.IGNORECASE
)

# Title block keywords we expect to find
TITLE_BLOCK_KEYWORDS = {
    "drawing_number": ["drg", "drawing no", "dwg no", "dwg.", "drawing number", "drg no", "no."],
    "revision": ["rev", "revision", "issue", "rev."],
    "scale": ["scale", "sc."],
    "date": ["date", "dated"],
    "material": ["material", "mat.", "mat:", "matl"],
    "projection": ["projection", "1st angle", "3rd angle", "first angle", "third angle"],
    "drawn_by": ["drawn", "drawn by", "drn", "drafter"],
    "checked_by": ["checked", "checked by", "chk", "chkd"],
    "approved": ["approved", "appd", "approved by"],
    "title": ["title", "description", "name"],
    "sheet": ["sheet", "sht", "page"],
    "tolerances": ["tolerance", "tol", "general tolerance", "unless otherwise"],
    "units": ["dimensions in", "units", "all dimensions", "dim in"],
}

# GD&T / drawing symbols we look for in text
GDT_SYMBOLS = ["⌀", "Ø", "ø", "dia", "diam", "diameter", "rad", "radius",
               "typ", "ref", "max", "min", "thru", "c'bore", "cbore",
               "c'sink", "csink", "dp", "deep", "eq sp", "equally spaced"]

# Standard text heights (mm at full scale) - ISO 3098
MIN_TEXT_HEIGHT_RATIO = 0.004  # Minimum text height as fraction of drawing height


# ── Helper Functions ──────────────────────────────────────────────────────

def find_drawing_folders(base_dir):
    """Find all Primary_Drawings folders."""
    folders = []
    base = Path(base_dir)
    direct = base / PRIMARY_FOLDER_NAME
    if direct.exists():
        folders.append((direct, base / ERROR_FOLDER_NAME))
    for item in base.iterdir():
        if item.is_dir() and item.name not in (PRIMARY_FOLDER_NAME, ERROR_FOLDER_NAME):
            primary = item / PRIMARY_FOLDER_NAME
            if primary.exists():
                folders.append((primary, item / ERROR_FOLDER_NAME))
    return folders


def get_drawing_files(folder):
    """Get all supported drawing files."""
    return sorted(
        f for f in folder.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    )


def pdf_page_to_cv2(pdf_path, page_num):
    """Convert PDF page to OpenCV image (BGR numpy array)."""
    doc = fitz.open(str(pdf_path))
    page = doc[page_num]
    pix = page.get_pixmap(dpi=DPI)
    img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
    doc.close()
    return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)


def pdf_page_count(pdf_path):
    """Get number of pages in a PDF."""
    doc = fitz.open(str(pdf_path))
    count = doc.page_count
    doc.close()
    return count


def load_image(file_path):
    """Load an image file as OpenCV BGR array."""
    img = cv2.imread(str(file_path))
    if img is None:
        raise ValueError(f"Cannot load image: {file_path}")
    return img


# ── CAD File Conversion ─────────────────────────────────────────────────

CAD_EXTENSIONS = {".dxf", ".dwg", ".dgn", ".stp", ".step", ".iges", ".igs", ".stl"}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".tiff", ".tif"}


def _fig_to_cv2(fig):
    """Convert a matplotlib figure to OpenCV BGR image (works with all versions)."""
    fig.canvas.draw()
    try:
        buf = np.asarray(fig.canvas.buffer_rgba())
        return cv2.cvtColor(buf, cv2.COLOR_RGBA2BGR)
    except Exception:
        w, h = fig.canvas.get_width_height()
        buf = np.frombuffer(fig.canvas.tostring_argb(), dtype=np.uint8).reshape(h, w, 4)
        return cv2.cvtColor(buf, cv2.COLOR_RGBA2BGR)


def convert_dxf_to_image(dxf_path):
    """Convert DXF file to OpenCV image using ezdxf + matplotlib."""
    try:
        import ezdxf
    except ImportError:
        print("      [WARN] ezdxf not installed. Run: pip install ezdxf")
        return _cad_fallback_convert(dxf_path)

    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        doc = ezdxf.readfile(str(dxf_path))
        msp = doc.modelspace()

        fig = plt.figure(dpi=DPI, figsize=(16, 12))
        ax = fig.add_axes([0, 0, 1, 1])

        try:
            from ezdxf.addons.drawing import RenderContext, Frontend
            from ezdxf.addons.drawing.matplotlib import MatplotlibBackend

            ctx = RenderContext(doc)
            out = MatplotlibBackend(ax)
            Frontend(ctx, out).draw_layout(msp)
        except (ImportError, TypeError):
            # Manual fallback: draw entities directly
            for entity in msp:
                etype = entity.dxftype()
                if etype == "LINE":
                    s, e = entity.dxf.start, entity.dxf.end
                    ax.plot([s.x, e.x], [s.y, e.y], 'k-', linewidth=0.5)
                elif etype == "CIRCLE":
                    c = entity.dxf.center
                    r = entity.dxf.radius
                    circle = plt.Circle((c.x, c.y), r, fill=False, color='black', linewidth=0.5)
                    ax.add_patch(circle)
                elif etype == "ARC":
                    import matplotlib.patches as mpatches
                    c = entity.dxf.center
                    r = entity.dxf.radius
                    arc = mpatches.Arc((c.x, c.y), 2*r, 2*r,
                                       angle=0, theta1=entity.dxf.start_angle,
                                       theta2=entity.dxf.end_angle, color='black', linewidth=0.5)
                    ax.add_patch(arc)
                elif etype in ("TEXT", "MTEXT"):
                    txt = entity.dxf.text if hasattr(entity.dxf, 'text') else str(entity.text)
                    ins = entity.dxf.insert if hasattr(entity.dxf, 'insert') else (0, 0)
                    ax.text(ins[0], ins[1], txt, fontsize=4, color='black')

        ax.set_aspect("equal")
        ax.autoscale()
        ax.axis("off")

        img = _fig_to_cv2(fig)
        plt.close(fig)
        return img

    except Exception as e:
        print(f"      [WARN] DXF render failed: {e}")
        return _cad_fallback_convert(dxf_path)


def convert_dwg_to_image(dwg_path):
    """Convert DWG file to image.

    Strategy:
    1. Try ODA File Converter (free tool from Open Design Alliance) to DXF
    2. Try LibreCAD command-line export
    3. Fallback: try loading with ezdxf (some .dwg files are actually DXF)
    """
    import subprocess
    import tempfile

    # Strategy 1: ODA File Converter
    oda_paths = [
        r"C:\Program Files\ODA\ODAFileConverter\ODAFileConverter.exe",
        r"C:\Program Files (x86)\ODA\ODAFileConverter\ODAFileConverter.exe",
    ]

    for oda in oda_paths:
        if os.path.exists(oda):
            try:
                tmp_dir = tempfile.mkdtemp(prefix="dwg_conv_")
                src_dir = str(Path(dwg_path).parent)
                fname = Path(dwg_path).name

                # ODA: input_folder output_folder version type recurse audit [filter]
                subprocess.run(
                    [oda, src_dir, tmp_dir, "ACAD2018", "DXF", "0", "1", fname],
                    timeout=60, capture_output=True,
                )

                # Find the converted DXF
                dxf_name = Path(dwg_path).stem + ".dxf"
                dxf_path = Path(tmp_dir) / dxf_name
                if dxf_path.exists():
                    img = convert_dxf_to_image(str(dxf_path))
                    # Cleanup
                    import shutil
                    shutil.rmtree(tmp_dir, ignore_errors=True)
                    if img is not None:
                        return img
            except Exception as e:
                print(f"      [WARN] ODA conversion failed: {e}")

    # Strategy 2: Try ezdxf directly (some DWG files are actually DXF format)
    try:
        import ezdxf
        doc = ezdxf.readfile(str(dwg_path))
        print("      (DWG loaded as DXF-compatible)")
        return convert_dxf_to_image(dwg_path)
    except Exception:
        pass

    # Strategy 3: LibreCAD CLI
    librecad_paths = [
        r"C:\Program Files\LibreCAD\LibreCAD.exe",
        r"C:\Program Files (x86)\LibreCAD\LibreCAD.exe",
    ]
    for lc in librecad_paths:
        if os.path.exists(lc):
            try:
                tmp_png = str(Path(dwg_path).with_suffix(".png"))
                subprocess.run(
                    [lc, str(dwg_path), "-o", tmp_png],
                    timeout=60, capture_output=True,
                )
                if os.path.exists(tmp_png):
                    img = cv2.imread(tmp_png)
                    os.remove(tmp_png)
                    if img is not None:
                        return img
            except Exception:
                pass

    return _cad_fallback_convert(dwg_path)


def convert_step_to_image(step_path):
    """Convert STEP/IGES file to image using trimesh or cadquery."""
    try:
        import trimesh
        scene = trimesh.load(str(step_path))

        # Render to image
        if hasattr(scene, 'geometry') and scene.geometry:
            # Get a combined mesh
            if isinstance(scene, trimesh.Scene):
                mesh = trimesh.util.concatenate(scene.dump())
            else:
                mesh = scene
        else:
            mesh = scene

        # Create a simple 2D projection (top-down view)
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(1, 1, figsize=(16, 12), dpi=DPI)

        # Project vertices onto XY plane
        vertices = mesh.vertices
        faces = mesh.faces

        from matplotlib.collections import PolyCollection
        polys = vertices[faces][:, :, :2]  # Take X,Y only
        collection = PolyCollection(polys, edgecolors='black', facecolors='white', linewidths=0.5)
        ax.add_collection(collection)
        ax.autoscale()
        ax.set_aspect('equal')
        ax.axis('off')

        img = _fig_to_cv2(fig)
        plt.close(fig)
        return img

    except ImportError:
        print("      [WARN] trimesh not installed. Run: pip install trimesh")
        return _cad_fallback_convert(step_path)
    except Exception as e:
        print(f"      [WARN] STEP/IGES render failed: {e}")
        return _cad_fallback_convert(step_path)


def convert_stl_to_image(stl_path):
    """Convert STL file to image."""
    try:
        import trimesh
        mesh = trimesh.load(str(stl_path))

        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from mpl_toolkits.mplot3d.art3d import Poly3DCollection

        fig = plt.figure(figsize=(16, 12), dpi=DPI)
        ax = fig.add_subplot(111, projection='3d')

        verts = mesh.vertices[mesh.faces]
        ax.add_collection3d(Poly3DCollection(verts, alpha=0.7,
                                              facecolor='lightblue', edgecolor='black', linewidths=0.3))

        # Auto-scale
        scale = mesh.vertices.flatten()
        ax.auto_scale_xyz([scale.min(), scale.max()],
                          [scale.min(), scale.max()],
                          [scale.min(), scale.max()])
        ax.axis('off')

        img = _fig_to_cv2(fig)
        plt.close(fig)
        return img

    except ImportError:
        print("      [WARN] trimesh not installed. Run: pip install trimesh")
        return _cad_fallback_convert(stl_path)
    except Exception as e:
        print(f"      [WARN] STL render failed: {e}")
        return _cad_fallback_convert(stl_path)


def _cad_fallback_convert(file_path):
    """Last-resort fallback: try to open with fitz (PyMuPDF supports some vector formats)."""
    try:
        doc = fitz.open(str(file_path))
        if doc.page_count > 0:
            page = doc[0]
            pix = page.get_pixmap(dpi=DPI)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            doc.close()
            return cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
        doc.close()
    except Exception:
        pass

    print(f"      [ERROR] Cannot convert '{Path(file_path).name}'. Install:")
    print(f"              DXF:  pip install ezdxf matplotlib")
    print(f"              DWG:  Install ODA File Converter (free)")
    print(f"              STEP/STL: pip install trimesh")
    return None


def load_cad_file(file_path):
    """Convert any CAD file to OpenCV image for analysis.

    Returns list of (page_label, cv2_image) tuples.
    Most CAD files produce a single page; DXF with multiple layouts may produce several.
    """
    ext = Path(file_path).suffix.lower()
    pages = []

    if ext == ".dxf":
        # DXF may have multiple layouts (Model, Paper Space)
        try:
            import ezdxf
            doc = ezdxf.readfile(str(file_path))
            layout_names = [l.name for l in doc.layouts if l.name != "Model"]

            # Always render Model space
            img = convert_dxf_to_image(file_path)
            if img is not None:
                pages.append(("Model", img))

            # Also render paper space layouts if they exist
            # (for simplicity, we just use Model space which has the drawing)
        except ImportError:
            img = convert_dxf_to_image(file_path)
            if img is not None:
                pages.append(("Drawing", img))
        except Exception:
            img = convert_dxf_to_image(file_path)
            if img is not None:
                pages.append(("Drawing", img))

    elif ext == ".dwg":
        img = convert_dwg_to_image(file_path)
        if img is not None:
            pages.append(("Drawing", img))

    elif ext == ".dgn":
        # Microstation DGN — try PyMuPDF fallback or ODA
        img = _cad_fallback_convert(file_path)
        if img is not None:
            pages.append(("Drawing", img))

    elif ext in {".stp", ".step", ".iges", ".igs"}:
        img = convert_step_to_image(file_path)
        if img is not None:
            pages.append(("Drawing", img))

    elif ext == ".stl":
        img = convert_stl_to_image(file_path)
        if img is not None:
            pages.append(("Drawing", img))

    else:
        img = _cad_fallback_convert(file_path)
        if img is not None:
            pages.append(("Drawing", img))

    return pages


# ── Analysis Functions ────────────────────────────────────────────────────

def extract_text_regions(img):
    """Use EasyOCR to extract all text with bounding boxes."""
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    reader = get_ocr_reader()
    results = reader.readtext(rgb, paragraph=False)
    # Each result: (bbox, text, confidence)
    # bbox is [[x1,y1],[x2,y2],[x3,y3],[x4,y4]]
    text_regions = []
    for bbox, text, conf in results:
        pts = np.array(bbox, dtype=np.int32)
        x_min = int(pts[:, 0].min())
        y_min = int(pts[:, 1].min())
        x_max = int(pts[:, 0].max())
        y_max = int(pts[:, 1].max())
        text_regions.append({
            "text": text,
            "confidence": conf,
            "x1": x_min, "y1": y_min,
            "x2": x_max, "y2": y_max,
            "bbox": bbox,
        })
    return text_regions


def detect_lines(img):
    """Detect lines in the drawing using Hough transform."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=80,
                            minLineLength=50, maxLineGap=10)
    return lines if lines is not None else []


def detect_drawing_border(img):
    """Detect the main drawing border/frame."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY_INV)

    # Look for the largest rectangle (the border)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    border = None
    max_area = 0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area > max_area and area > (h * w * 0.3):
            x, y, bw, bh = cv2.boundingRect(cnt)
            border = (x, y, x + bw, y + bh)
            max_area = area

    return border


def detect_title_block_region(img, border):
    """Estimate the title block location (typically bottom-right)."""
    h, w = img.shape[:2]

    if border:
        bx1, by1, bx2, by2 = border
        # Title block is usually in the bottom-right ~30% width, ~20% height
        tb_x1 = int(bx1 + (bx2 - bx1) * 0.60)
        tb_y1 = int(by1 + (by2 - by1) * 0.78)
        tb_x2 = bx2
        tb_y2 = by2
    else:
        tb_x1 = int(w * 0.60)
        tb_y1 = int(h * 0.78)
        tb_x2 = w
        tb_y2 = h

    return (tb_x1, tb_y1, tb_x2, tb_y2)


def is_in_region(text_region, area):
    """Check if a text region falls within a given area."""
    ax1, ay1, ax2, ay2 = area
    tx = (text_region["x1"] + text_region["x2"]) / 2
    ty = (text_region["y1"] + text_region["y2"]) / 2
    return ax1 <= tx <= ax2 and ay1 <= ty <= ay2


def check_title_block(text_regions, title_block_region, img_h, img_w):
    """Check title block for missing/incomplete fields."""
    errors = []

    # Get text in the title block area
    tb_texts = [
        tr for tr in text_regions
        if is_in_region(tr, title_block_region)
    ]
    all_tb_text = " ".join(t["text"].lower() for t in tb_texts)

    # Check for required fields
    required_checks = {
        "drawing_number": {
            "label": "Drawing Number",
            "severity": "HIGH",
            "desc": "No drawing/DWG number found in title block (ISO 7200 / ASME Y14.1 requirement)"
        },
        "revision": {
            "label": "Revision",
            "severity": "HIGH",
            "desc": "No revision identifier found in title block (ISO 7200 requirement)"
        },
        "scale": {
            "label": "Scale",
            "severity": "HIGH",
            "desc": "No scale indication found in title block (ISO 5455 requirement)"
        },
        "date": {
            "label": "Date",
            "severity": "MEDIUM",
            "desc": "No date field found in title block (ISO 7200 requirement)"
        },
        "projection": {
            "label": "Projection Symbol",
            "severity": "MEDIUM",
            "desc": "No projection method (1st/3rd angle) indicated (ISO 128 requirement)"
        },
        "material": {
            "label": "Material",
            "severity": "MEDIUM",
            "desc": "No material specification found in title block"
        },
        "tolerances": {
            "label": "General Tolerances",
            "severity": "MEDIUM",
            "desc": "No general tolerance note found (ISO 2768 / ASME Y14.5 recommended)"
        },
    }

    tbx1, tby1, tbx2, tby2 = title_block_region

    for field_key, check in required_checks.items():
        keywords = TITLE_BLOCK_KEYWORDS.get(field_key, [])
        found = any(kw in all_tb_text for kw in keywords)

        # Special check for scale: also look for patterns like "1:10", "1/2", "NTS"
        if field_key == "scale" and not found:
            found = bool(re.search(r"\d\s*:\s*\d|nts|not to scale|full size", all_tb_text))

        # Special check for date: look for date-like patterns
        if field_key == "date" and not found:
            found = bool(re.search(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}[/\-.]\d{1,2}", all_tb_text))

        # Special check for projection: also look for the symbol area
        if field_key == "projection" and not found:
            found = bool(re.search(r"angle|proj", all_tb_text))

        if not found:
            errors.append({
                "error_id": 0,  # Will be assigned later
                "category": "TITLE BLOCK",
                "description": check["desc"],
                "severity": check["severity"],
                "x1": tbx1, "y1": tby1, "x2": tbx2, "y2": tby2,
                "region": "title_block",
            })

    return errors


def check_dimensions(text_regions, img_h, img_w):
    """Check dimension annotations for formatting issues."""
    errors = []

    dim_regions = []
    for tr in text_regions:
        text = tr["text"].strip()
        # Look for dimension-like text (numbers, possibly with units)
        if DIM_PATTERN.search(text):
            dim_regions.append(tr)

    # Check 1: Dimensions with inconsistent decimal places
    decimal_places = []
    for tr in dim_regions:
        matches = re.findall(r"(\d+\.\d+)", tr["text"])
        for m in matches:
            dp = len(m.split(".")[1])
            decimal_places.append((dp, tr))

    if decimal_places:
        # Find the most common decimal place count
        dp_counts = {}
        for dp, _ in decimal_places:
            dp_counts[dp] = dp_counts.get(dp, 0) + 1
        most_common_dp = max(dp_counts, key=dp_counts.get)

        for dp, tr in decimal_places:
            if dp != most_common_dp and dp_counts[dp] <= 1:
                errors.append({
                    "error_id": 0,
                    "category": "DIMENSION FORMAT",
                    "description": f"Inconsistent decimal places in dimension '{tr['text']}' "
                                   f"(has {dp} decimal places, most dimensions use {most_common_dp}). "
                                   f"ISO 129-1 requires consistent decimal notation.",
                    "severity": "MEDIUM",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "dimension",
                })

    # Check 2: Very small text that may be unreadable
    for tr in text_regions:
        text_h = tr["y2"] - tr["y1"]
        if text_h < img_h * MIN_TEXT_HEIGHT_RATIO and len(tr["text"]) > 1:
            errors.append({
                "error_id": 0,
                "category": "TEXT READABILITY",
                "description": f"Text '{tr['text'][:30]}' may be too small to read. "
                               f"ISO 3098 requires minimum character height of 2.5mm.",
                "severity": "LOW",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "text",
            })

    # Check 3: Low confidence OCR text (might indicate poor text quality)
    for tr in text_regions:
        if tr["confidence"] < 0.3 and len(tr["text"]) > 2:
            errors.append({
                "error_id": 0,
                "category": "TEXT READABILITY",
                "description": f"Text near this area is unclear/unreadable ('{tr['text'][:20]}...'). "
                               f"Ensure text meets ISO 3098 legibility requirements.",
                "severity": "LOW",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "text",
            })

    return errors


def check_line_quality(img, lines):
    """Check for line quality issues."""
    errors = []
    h, w = img.shape[:2]

    if len(lines) == 0:
        errors.append({
            "error_id": 0,
            "category": "LINE WORK",
            "description": "Very few or no detectable lines in drawing. "
                           "Possible image quality issue or blank drawing.",
            "severity": "HIGH",
            "x1": 0, "y1": 0, "x2": w, "y2": h,
            "region": "full",
        })
        return errors

    # Check for very short line segments that might indicate broken lines
    # Group nearby endpoints to find gaps
    endpoints = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        endpoints.append((x1, y1))
        endpoints.append((x2, y2))

    # Look for clusters of endpoints that are close together (potential gaps)
    gap_threshold = max(3, int(min(h, w) * 0.003))
    gap_clusters = []
    visited = set()

    for i, (x1, y1) in enumerate(endpoints):
        if i in visited:
            continue
        cluster = [(x1, y1)]
        for j, (x2, y2) in enumerate(endpoints):
            if j != i and j not in visited:
                dist = math.sqrt((x2 - x1) ** 2 + (y2 - y1) ** 2)
                if 1 < dist < gap_threshold:
                    cluster.append((x2, y2))
                    visited.add(j)
        if len(cluster) >= 3:
            cx = int(np.mean([p[0] for p in cluster]))
            cy = int(np.mean([p[1] for p in cluster]))
            gap_clusters.append((cx, cy))

    # Report up to 5 gap clusters
    for cx, cy in gap_clusters[:5]:
        margin = max(20, int(min(h, w) * 0.02))
        errors.append({
            "error_id": 0,
            "category": "LINE WORK",
            "description": "Possible line gap or broken line detected. "
                           "Lines should meet cleanly at intersections (ISO 128-20).",
            "severity": "LOW",
            "x1": max(0, cx - margin), "y1": max(0, cy - margin),
            "x2": min(w, cx + margin), "y2": min(h, cy + margin),
            "region": "linework",
        })

    return errors


def check_border_frame(img, border):
    """Check if drawing has a proper border/frame."""
    errors = []
    h, w = img.shape[:2]

    if border is None:
        errors.append({
            "error_id": 0,
            "category": "BORDER/FRAME",
            "description": "No drawing border/frame detected. "
                           "Drawings should have a border per ISO 5457.",
            "severity": "HIGH",
            "x1": 0, "y1": 0, "x2": w, "y2": int(h * 0.05),
            "region": "border",
        })
    return errors


def check_views_and_sections(text_regions, img_h, img_w):
    """Check for view labeling and section references."""
    errors = []

    all_text_lower = " ".join(t["text"].lower() for t in text_regions)

    # Look for section indicators (A-A, B-B, etc.)
    section_labels = re.findall(r"section\s+([a-z])\s*[-–]\s*\1", all_text_lower)
    section_refs = re.findall(r"([a-z])\s*[-–]\s*\1", all_text_lower)

    # Look for view labels
    view_labels = re.findall(r"view\s+[a-z]", all_text_lower)

    # Look for detail labels
    detail_labels = re.findall(r"detail\s+[a-z]", all_text_lower)

    # Check for "DETAIL" references that might not have matching callouts
    detail_refs_in_text = set()
    for m in re.finditer(r"detail\s+([a-z])", all_text_lower):
        detail_refs_in_text.add(m.group(1))

    # Check for bubble/balloon references (circled letters/numbers)
    # These are hard to detect without AI, but we can check text references
    bubble_refs = set()
    for tr in text_regions:
        text = tr["text"].strip()
        # Single letter or number in a small region might be a bubble
        if len(text) <= 2 and text.isalnum():
            text_h = tr["y2"] - tr["y1"]
            text_w = tr["x2"] - tr["x1"]
            aspect = text_w / max(text_h, 1)
            if 0.5 < aspect < 2.0:  # Roughly square = might be in a bubble
                bubble_refs.add(text.lower())

    # Check: If we see section views but very few section labels
    if len(section_refs) > 0 and len(section_labels) == 0:
        errors.append({
            "error_id": 0,
            "category": "VIEW/SECTION LABELS",
            "description": "Section cut lines detected but section labels may be incomplete. "
                           "Each section view needs a clear label (e.g., 'SECTION A-A') per ISO 128-40.",
            "severity": "MEDIUM",
            "x1": 0, "y1": int(img_h * 0.4),
            "x2": img_w, "y2": int(img_h * 0.6),
            "region": "sections",
        })

    return errors


def check_dimension_overlap(text_regions, img_h, img_w):
    """Check for overlapping dimension texts."""
    errors = []

    # Get dimension-like text regions
    dim_texts = []
    for tr in text_regions:
        if DIM_PATTERN.search(tr["text"]):
            dim_texts.append(tr)

    # Check for overlapping bounding boxes
    for i in range(len(dim_texts)):
        for j in range(i + 1, len(dim_texts)):
            a = dim_texts[i]
            b = dim_texts[j]

            # Check overlap
            overlap_x = max(0, min(a["x2"], b["x2"]) - max(a["x1"], b["x1"]))
            overlap_y = max(0, min(a["y2"], b["y2"]) - max(a["y1"], b["y1"]))

            if overlap_x > 0 and overlap_y > 0:
                area_a = (a["x2"] - a["x1"]) * (a["y2"] - a["y1"])
                area_b = (b["x2"] - b["x1"]) * (b["y2"] - b["y1"])
                overlap_area = overlap_x * overlap_y
                min_area = min(area_a, area_b)

                if min_area > 0 and overlap_area / min_area > 0.3:
                    errors.append({
                        "error_id": 0,
                        "category": "DIMENSION OVERLAP",
                        "description": f"Overlapping dimension texts: '{a['text']}' and '{b['text']}'. "
                                       f"Dimensions should not overlap (ISO 129-1).",
                        "severity": "MEDIUM",
                        "x1": min(a["x1"], b["x1"]),
                        "y1": min(a["y1"], b["y1"]),
                        "x2": max(a["x2"], b["x2"]),
                        "y2": max(a["y2"], b["y2"]),
                        "region": "dimension",
                    })

    return errors


def check_duplicate_text(text_regions, img_h, img_w):
    """Check for duplicate/repeated labels that shouldn't be repeated."""
    errors = []

    # Group texts by their content (case-insensitive)
    text_groups = {}
    for tr in text_regions:
        key = tr["text"].strip().lower()
        if len(key) > 2:  # Skip single chars
            if key not in text_groups:
                text_groups[key] = []
            text_groups[key].append(tr)

    # Check for suspicious duplicates (same label appearing multiple times far apart)
    for key, group in text_groups.items():
        if len(group) >= 3:
            # Check if these are far apart (which is fine for repeated dimensions)
            # but flag if they're labels that shouldn't repeat
            is_dimension = DIM_PATTERN.match(key)
            if not is_dimension and not key.isdigit():
                # This might be a repeated label
                errors.append({
                    "error_id": 0,
                    "category": "DUPLICATE LABEL",
                    "description": f"Text '{group[0]['text']}' appears {len(group)} times. "
                                   f"Check if this is intentional or a drafting error.",
                    "severity": "LOW",
                    "x1": group[0]["x1"], "y1": group[0]["y1"],
                    "x2": group[0]["x2"], "y2": group[0]["y2"],
                    "region": "text",
                })

    return errors


# ═══════════════════════════════════════════════════════════════════════════
# E1-E10 ERROR CHECKS  (simple, generalised rules — works on any drawing)
# ═══════════════════════════════════════════════════════════════════════════

# ── Shared helper ────────────────────────────────────────────────────────

def _detect_circles(img):
    """Detect circles with strict filtering. Returns list of {cx,cy,r}."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (9, 9), 2)
    h, w = img.shape[:2]
    circles = cv2.HoughCircles(
        blur, cv2.HOUGH_GRADIENT, dp=1.2,
        minDist=max(30, int(min(h, w) * 0.04)),
        param1=120, param2=55,
        minRadius=max(10, int(min(h, w) * 0.01)),
        maxRadius=int(min(h, w) * 0.15),
    )
    if circles is None:
        return []
    edges = cv2.Canny(blur, 50, 150)
    out = []
    for cx, cy, r in np.round(circles[0]).astype(int)[:30]:
        hits = 0
        for k in range(24):
            ang = 2 * math.pi * k / 24
            px = int(cx + r * math.cos(ang))
            py = int(cy + r * math.sin(ang))
            if 0 <= px < w and 0 <= py < h:
                for dx in range(-2, 3):
                    for dy in range(-2, 3):
                        nx, ny = px + dx, py + dy
                        if 0 <= nx < w and 0 <= ny < h and edges[ny, nx] > 0:
                            hits += 1; break
                    else:
                        continue
                    break
        if hits >= 6:
            out.append({"cx": cx, "cy": cy, "r": r})
    return out


def _dim_texts(text_regions):
    """Return text regions that look like dimension values."""
    return [tr for tr in text_regions if DIM_PATTERN.search(tr["text"])]




# ═══════════════════════════════════════════════════════════════════════════
# E1 – E10 ERROR CHECKS  (simple, generalised rules for ANY drawing)
# Each check returns a list of error dicts.  Max ~5 errors per check.
# ═══════════════════════════════════════════════════════════════════════════


# ── E1: Dimension not centre-aligned ────────────────────────────────────
# Rule: dimension text must be centred on its dimension line (horizontally
#       or vertically).  OCR gives us dimension-like text and lines gives
#       us nearby horizontal/vertical lines.  If the text midpoint is far
#       from the midpoint of the nearest parallel line, flag it.

def check_E1_arrow_inverse(text_regions, lines, img_h, img_w):
    errors = []
    dims = [tr for tr in text_regions if DIM_PATTERN.search(tr["text"])]
    if not dims or len(lines) == 0:
        return errors

    # Build list of horizontal & vertical line midpoints
    h_lines = []  # (mid_x, mid_y, length)
    v_lines = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        ln = math.sqrt((x2 - x1)**2 + (y2 - y1)**2)
        if ln < 40:
            continue
        ang = math.degrees(math.atan2(abs(y2 - y1), abs(x2 - x1)))
        mx, my = (x1 + x2) / 2, (y1 + y2) / 2
        if ang < 10:
            h_lines.append((mx, my, x1, x2, y1))
        elif ang > 80:
            v_lines.append((mx, my, y1, y2, x1))

    tol = img_w * 0.02  # 2 % of width

    for tr in dims:
        if len(errors) >= 5:
            break
        tcx = (tr["x1"] + tr["x2"]) / 2
        tcy = (tr["y1"] + tr["y2"]) / 2

        # Find closest horizontal line within vertical proximity
        best_offset = None
        for mx, my, lx1, lx2, ly in h_lines:
            if abs(tcy - ly) < img_h * 0.04 and lx1 - tol < tcx < lx2 + tol:
                line_mid_x = (lx1 + lx2) / 2
                off = abs(tcx - line_mid_x)
                line_len = lx2 - lx1
                if line_len > 0 and off / line_len > 0.25:
                    if best_offset is None or off > best_offset:
                        best_offset = off

        if best_offset is not None and best_offset > tol * 2:
            errors.append({
                "error_id": 0,
                "category": "DIMENSION ALIGNMENT",
                "description": f"Dimension '{tr['text'].strip()}' is not centred on its "
                               f"dimension line (offset ~{int(best_offset)}px). "
                               f"ISO 129-1 requires centred placement.",
                "severity": "MEDIUM",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "dimension",
            })

    return errors


# ── E2: Centre line missing / misaligned ────────────────────────────────
# Rule: every circle (hole/shaft) needs a centre mark or centre lines.

def check_E2_center_aligned(img, lines, img_h, img_w):
    errors = []
    circles = _detect_circles(img)
    if not circles:
        return errors

    min_r = max(15, int(min(img_h, img_w) * 0.015))
    big = sorted([c for c in circles if c["r"] >= min_r],
                 key=lambda c: c["r"], reverse=True)[:10]

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    for circ in big:
        if len(errors) >= 5:
            break
        cx, cy, r = circ["cx"], circ["cy"], circ["r"]
        # Check for centre-mark cross: sample a thin + through the centre
        half = max(4, int(r * 0.4))
        rx1, ry1 = max(0, cx - half), max(0, cy - 1)
        rx2, ry2 = min(img_w, cx + half), min(img_h, cy + 2)
        h_strip = gray[ry1:ry2, rx1:rx2] if ry2 > ry1 and rx2 > rx1 else np.array([255])

        vx1, vy1 = max(0, cx - 1), max(0, cy - half)
        vx2, vy2 = min(img_w, cx + 2), min(img_h, cy + half)
        v_strip = gray[vy1:vy2, vx1:vx2] if vy2 > vy1 and vx2 > vx1 else np.array([255])

        h_dark = float(np.mean(h_strip < 128))
        v_dark = float(np.mean(v_strip < 128))
        has_cross = h_dark > 0.25 and v_dark > 0.25

        if not has_cross:
            margin = int(r * 1.5)
            errors.append({
                "error_id": 0,
                "category": "CENTRE LINE",
                "description": f"Circular feature (r={r}px) at ({cx},{cy}) appears to "
                               f"lack centre lines / centre mark. Required per "
                               f"ISO 128-20 / ASME Y14.2.",
                "severity": "MEDIUM",
                "x1": cx - margin, "y1": cy - margin,
                "x2": cx + margin, "y2": cy + margin,
                "region": "centerline",
            })

    return errors


# ── E3: Views projection not aligned ───────────────────────────────────
# Rule: look for view / section labels. If multiple views exist they should
#       share alignment (same-row views share y, same-col views share x).

def check_E3_view_alignment(text_regions, border, img_h, img_w):
    errors = []

    view_pat = re.compile(
        r"(SECTION\s+[A-Z]\s*[-–]\s*[A-Z]|VIEW\s+[A-Z]|DETAIL\s+[A-Z]"
        r"|FRONT|TOP|SIDE|RIGHT|LEFT|BOTTOM|ELEVATION|PLAN)",
        re.IGNORECASE,
    )
    view_labels = []
    for tr in text_regions:
        if view_pat.search(tr["text"]):
            cx = (tr["x1"] + tr["x2"]) / 2
            cy = (tr["y1"] + tr["y2"]) / 2
            view_labels.append({"tr": tr, "cx": cx, "cy": cy})

    if len(view_labels) < 2:
        return errors

    # Check horizontal alignment: views with similar y should have ~same y
    tol_y = img_h * 0.08
    tol_x = img_w * 0.08
    flagged = set()

    for i in range(len(view_labels)):
        for j in range(i + 1, len(view_labels)):
            if len(errors) >= 5:
                return errors
            a, b = view_labels[i], view_labels[j]
            dy = abs(a["cy"] - b["cy"])
            dx = abs(a["cx"] - b["cx"])

            # Same row but y drifts
            if dx > img_w * 0.15 and tol_y < dy < img_h * 0.3:
                key = (i, j)
                if key not in flagged:
                    flagged.add(key)
                    errors.append({
                        "error_id": 0,
                        "category": "VIEW ALIGNMENT",
                        "description": f"Views '{a['tr']['text'].strip()}' and "
                                       f"'{b['tr']['text'].strip()}' appear vertically "
                                       f"misaligned by ~{int(dy)}px. Orthographic views "
                                       f"must maintain projection alignment (ISO 128-30).",
                        "severity": "MEDIUM",
                        "x1": min(a["tr"]["x1"], b["tr"]["x1"]),
                        "y1": min(a["tr"]["y1"], b["tr"]["y1"]),
                        "x2": max(a["tr"]["x2"], b["tr"]["x2"]),
                        "y2": max(a["tr"]["y2"], b["tr"]["y2"]),
                        "region": "view",
                    })

    return errors


# ── E4: Hole centre dimensions not picked at hole centre ───────────────
# Rule: circles that look like holes should have dimension lines that
#       originate at or pass through their centre.

def check_E4_hole_center(img, text_regions, lines, img_h, img_w):
    errors = []
    circles = _detect_circles(img)
    if not circles:
        return errors

    min_r = max(10, int(min(img_h, img_w) * 0.01))
    max_r = int(min(img_h, img_w) * 0.08)
    holes = [c for c in circles if min_r < c["r"] < max_r]
    holes.sort(key=lambda c: c["r"], reverse=True)

    dims = _dim_texts(text_regions)
    if not dims:
        return errors

    for hole in holes[:10]:
        if len(errors) >= 5:
            break
        cx, cy, r = hole["cx"], hole["cy"], hole["r"]
        # Is there a dimension that references this hole's centre?
        nearby_dim = False
        for tr in dims:
            tcx = (tr["x1"] + tr["x2"]) / 2
            tcy = (tr["y1"] + tr["y2"]) / 2
            dist = math.sqrt((tcx - cx)**2 + (tcy - cy)**2)
            if dist < r * 4:
                nearby_dim = True
                break

        if not nearby_dim:
            continue

        # Check if any line endpoint is near the hole centre
        centre_tol = max(8, int(r * 0.35))
        has_line_at_centre = False
        for line in lines:
            x1, y1, x2, y2 = line[0]
            for lx, ly in [(x1, y1), (x2, y2)]:
                if abs(lx - cx) < centre_tol and abs(ly - cy) < centre_tol:
                    has_line_at_centre = True
                    break
            if has_line_at_centre:
                break

        if not has_line_at_centre:
            margin = int(r * 1.8)
            errors.append({
                "error_id": 0,
                "category": "HOLE CENTRE",
                "description": f"Hole at ({cx},{cy}) r={r}px — no dimension line appears "
                               f"to originate at its centre. Pick dimensions from hole "
                               f"centre (ISO 129-1).",
                "severity": "MEDIUM",
                "x1": max(0, cx - margin), "y1": max(0, cy - margin),
                "x2": min(img_w, cx + margin), "y2": min(img_h, cy + margin),
                "region": "hole",
            })

    return errors


# ── E5: Tolerance value missing / wrong ─────────────────────────────────
# Rule: (a) general tolerance note must exist in title block,
#       (b) if dimensions exist but zero tolerances found and no general
#           tolerance note → flag.

def check_E5_tolerance(text_regions, title_block_region, img_h, img_w):
    errors = []

    tb_texts = [tr for tr in text_regions if is_in_region(tr, title_block_region)]
    body_texts = [tr for tr in text_regions if not is_in_region(tr, title_block_region)]
    all_tb = " ".join(t["text"].lower() for t in tb_texts)

    has_gen_tol = bool(re.search(
        r"tolerance|tol[. ]|iso\s*2768|general tol|unless otherwise", all_tb))

    if not has_gen_tol:
        tbx1, tby1, tbx2, tby2 = title_block_region
        errors.append({
            "error_id": 0,
            "category": "TOLERANCE",
            "description": "No general tolerance note or ISO 2768 class found in "
                           "title block. Required per ISO 2768 / ASME Y14.5.",
            "severity": "HIGH",
            "x1": tbx1, "y1": tby1, "x2": tbx2, "y2": tby2,
            "region": "title_block",
        })

    # Check body for any tolerance annotations
    tol_pat = re.compile(r"[±]\s*\d|[+]\s*/?\s*-\s*\d|\+\s*\d.*-\s*\d")
    has_tol = any(tol_pat.search(tr["text"]) for tr in body_texts)
    dims = _dim_texts(body_texts)

    if len(dims) > 5 and not has_tol and not has_gen_tol:
        errors.append({
            "error_id": 0,
            "category": "TOLERANCE",
            "description": f"{len(dims)} dimensions found but no tolerance annotations "
                           f"and no general tolerance note. Functional dimensions must "
                           f"have tolerances (ISO 2768 / ASME Y14.5).",
            "severity": "HIGH",
            "x1": 0, "y1": 0, "x2": img_w, "y2": int(img_h * 0.05),
            "region": "tolerance",
        })

    return errors


# ── E6: Bubble / balloon issues ─────────────────────────────────────────
# Rule: balloons should be sequential (no gaps, no duplicates).

def check_E6_bubbles(img, text_regions, img_h, img_w):
    errors = []
    circles = _detect_circles(img)
    if not circles:
        return errors

    # Filter bubble-sized circles
    min_r = max(8, int(min(img_h, img_w) * 0.006))
    max_r = max(30, int(min(img_h, img_w) * 0.025))
    bubbles = [c for c in circles if min_r < c["r"] < max_r]

    # Match numbers inside bubbles
    numbers = []
    for circ in bubbles:
        for tr in text_regions:
            tcx = (tr["x1"] + tr["x2"]) / 2
            tcy = (tr["y1"] + tr["y2"]) / 2
            dist = math.sqrt((tcx - circ["cx"])**2 + (tcy - circ["cy"])**2)
            text = tr["text"].strip()
            if dist < circ["r"] * 1.3 and text.isdigit():
                numbers.append(int(text))
                break

    if len(numbers) < 2:
        return errors

    numbers.sort()
    expected = set(range(min(numbers), max(numbers) + 1))
    missing = sorted(expected - set(numbers))

    if missing and len(missing) <= len(numbers):
        errors.append({
            "error_id": 0,
            "category": "BALLOON",
            "description": f"Balloon numbering has gaps — missing: {missing}. "
                           f"Numbers must be sequential (ISO 6433).",
            "severity": "HIGH",
            "x1": 0, "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.05),
            "region": "bubble",
        })

    from collections import Counter
    dups = {n: c for n, c in Counter(numbers).items() if c > 1}
    if dups:
        errors.append({
            "error_id": 0,
            "category": "BALLOON",
            "description": f"Duplicate balloon numbers: {dups}. "
                           f"Each item needs a unique number (ISO 6433).",
            "severity": "HIGH",
            "x1": 0, "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.05),
            "region": "bubble",
        })

    return errors


# ── E7: Decimal inconsistency ──────────────────────────────────────────
# Rule: (a) all dims use same number of decimal places,
#       (b) don't mix '.' and ',' as decimal separator,
#       (c) always include leading zero.

def check_E7_decimal(text_regions, title_block_region, img_h, img_w):
    errors = []
    body = [tr for tr in text_regions if not is_in_region(tr, title_block_region)]

    # Gather decimal dimensions
    dp_map = {}  # decimal_places -> count
    all_decs = []
    for tr in body:
        for m in re.findall(r"(\d+\.\d+)", tr["text"]):
            dp = len(m.split(".")[1])
            dp_map[dp] = dp_map.get(dp, 0) + 1
            all_decs.append((m, dp, tr))

    if len(all_decs) < 2:
        return errors

    # Most common dp
    common_dp = max(dp_map, key=dp_map.get)
    for val, dp, tr in all_decs:
        if len(errors) >= 5:
            break
        if dp != common_dp:
            errors.append({
                "error_id": 0,
                "category": "DECIMAL NOTATION",
                "description": f"'{val}' has {dp} decimal places; most use {common_dp}. "
                               f"Decimal notation must be consistent (ISO 129-1).",
                "severity": "MEDIUM",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "dimension",
            })

    # Mixed separators (point vs comma)
    has_dot = any(re.search(r"\d\.\d", tr["text"]) for tr in body)
    has_comma = any(re.search(r"\d,\d{1,3}(?!\d)", tr["text"]) for tr in body)
    if has_dot and has_comma:
        errors.append({
            "error_id": 0,
            "category": "DECIMAL NOTATION",
            "description": "Mixed decimal separators ('.' and ',') in same drawing. "
                           "Use one notation throughout (ISO 129-1).",
            "severity": "HIGH",
            "x1": 0, "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.05),
            "region": "dimension",
        })

    # Missing leading zero
    for tr in body:
        if len(errors) >= MAX_ERRORS_PER_CHECK:
            break
        if re.search(r"(?<!\d)\.(\d+)", tr["text"]):
            errors.append({
                "error_id": 0,
                "category": "DECIMAL NOTATION",
                "description": f"Missing leading zero in '{tr['text'].strip()}'. "
                               f"Write '0.x' not '.x' (ISO 129-1).",
                "severity": "MEDIUM",
                "x1": tr["x1"], "y1": tr["y1"],
                "x2": tr["x2"], "y2": tr["y2"],
                "region": "dimension",
            })

    return errors


# ── E8: Delimiter / notation inconsistency ──────────────────────────────
# Rule: (a) use consistent diameter symbol (Ø vs DIA, not both),
#       (b) proper multiplication sign (× not x for repeat counts).

def check_E8_delimiter(text_regions, title_block_region, img_h, img_w):
    errors = []
    body = [tr for tr in text_regions if not is_in_region(tr, title_block_region)]

    # Check for mixed diameter notation across whole drawing
    has_symbol = False
    has_word = False
    for tr in body:
        t = tr["text"]
        if re.search(r"[Øø⌀]", t):
            has_symbol = True
        if re.search(r"\bdia\.?\b", t, re.IGNORECASE):
            has_word = True

    if has_symbol and has_word:
        errors.append({
            "error_id": 0,
            "category": "SYMBOL NOTATION",
            "description": "Mixed diameter notation: both 'Ø' symbol and 'DIA' text used. "
                           "Standardise to one form (ISO 129-1).",
            "severity": "MEDIUM",
            "x1": 0, "y1": 0,
            "x2": img_w, "y2": int(img_h * 0.05),
            "region": "dimension",
        })

    # Check per-text issues
    for tr in body:
        if len(errors) >= MAX_ERRORS_PER_CHECK:
            break
        text = tr["text"].strip()

        # 'x' used as multiply in "4x10" style
        if re.search(r"\d\s*x\s*\d", text, re.IGNORECASE):
            if not re.search(r"0x[0-9a-f]", text, re.IGNORECASE):
                errors.append({
                    "error_id": 0,
                    "category": "SYMBOL NOTATION",
                    "description": f"'{text}': letter 'x' may be used instead of '×'. "
                                   f"Use proper multiply sign (ISO 129-1).",
                    "severity": "LOW",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "dimension",
                })

    return errors


# ── E9: Sheet number missing ───────────────────────────────────────────
# Rule: title block must contain sheet numbering (e.g. "Sheet 1 of 3").

def check_E9_sheet_number(text_regions, title_block_region, img_h, img_w):
    errors = []
    all_text = " ".join(t["text"].lower() for t in text_regions)

    patterns = [
        re.compile(r"sheet\s*\.?\s*\d+\s*(of|/)\s*\d+", re.IGNORECASE),
        re.compile(r"sht\s*\.?\s*\d+\s*(of|/)\s*\d+", re.IGNORECASE),
        re.compile(r"page\s*\d+\s*(of|/)\s*\d+", re.IGNORECASE),
        re.compile(r"sheet\s*:?\s*\d+", re.IGNORECASE),
        re.compile(r"sht\s*\.?\s*:?\s*\d+", re.IGNORECASE),
    ]

    found = any(p.search(all_text) for p in patterns)

    if not found:
        tbx1, tby1, tbx2, tby2 = title_block_region
        errors.append({
            "error_id": 0,
            "category": "SHEET NUMBER",
            "description": "No sheet number found (e.g. 'Sheet 1 of 1'). "
                           "Every sheet must include numbering (ISO 7200).",
            "severity": "HIGH",
            "x1": tbx1, "y1": tby1, "x2": tbx2, "y2": tby2,
            "region": "title_block",
        })

    # Validate X of Y
    for tr in text_regions:
        m = re.search(r"(?:sheet|sht|page)\s*\.?\s*(\d+)\s*(?:of|/)\s*(\d+)",
                      tr["text"], re.IGNORECASE)
        if m:
            cur, tot = int(m.group(1)), int(m.group(2))
            if cur > tot:
                errors.append({
                    "error_id": 0,
                    "category": "SHEET NUMBER",
                    "description": f"Sheet {cur} of {tot} — current exceeds total.",
                    "severity": "HIGH",
                    "x1": tr["x1"], "y1": tr["y1"],
                    "x2": tr["x2"], "y2": tr["y2"],
                    "region": "title_block",
                })

    return errors


# ── E10: Name / label repeated ──────────────────────────────────────────
# Rule: view labels (SECTION A-A, VIEW A, DETAIL B) must be unique.
#       Part names in title block should not be duplicated.

def check_E10_name_repeated(text_regions, title_block_region, img_h, img_w):
    errors = []
    body = [tr for tr in text_regions if not is_in_region(tr, title_block_region)]

    # Collect view / section / detail labels
    label_pat = re.compile(
        r"(SECTION\s+[A-Z]\s*[-–]\s*[A-Z]|VIEW\s+[A-Z]|DETAIL\s+[A-Z])",
        re.IGNORECASE,
    )
    labels = {}
    for tr in body:
        m = label_pat.search(tr["text"])
        if m:
            key = re.sub(r"\s+", " ", m.group(1)).upper()
            labels.setdefault(key, []).append(tr)

    for key, regions in labels.items():
        if len(errors) >= 5:
            break
        if len(regions) > 1:
            r0 = regions[0]
            errors.append({
                "error_id": 0,
                "category": "REPEATED LABEL",
                "description": f"Label '{key}' appears {len(regions)} times. "
                               f"Each view/section/detail must be unique "
                               f"(ISO 128-30 / ASME Y14.3).",
                "severity": "HIGH",
                "x1": r0["x1"], "y1": r0["y1"],
                "x2": r0["x2"], "y2": r0["y2"],
                "region": "view_label",
            })

    # Repeated non-dimension body text in close proximity
    body_labels = {}
    skip = {"typ", "ref", "max", "min", "thru", "both sides", "see note",
            "see notes", "both ends", "all over", "unless otherwise stated"}
    for tr in body:
        text = tr["text"].strip()
        key = text.lower()
        if len(key) > 3 and not DIM_PATTERN.match(key) and not key.isdigit() and key not in skip:
            body_labels.setdefault(key, []).append(tr)

    for key, regions in body_labels.items():
        if len(errors) >= MAX_ERRORS_PER_CHECK:
            break
        if len(regions) >= 3:
            xs = [(r["x1"] + r["x2"]) / 2 for r in regions]
            ys = [(r["y1"] + r["y2"]) / 2 for r in regions]
            if (max(xs) - min(xs) < img_w * 0.15 and
                    max(ys) - min(ys) < img_h * 0.15):
                errors.append({
                    "error_id": 0,
                    "category": "REPEATED LABEL",
                    "description": f"'{regions[0]['text']}' repeated {len(regions)}× in "
                                   f"close proximity — possible duplication error.",
                    "severity": "MEDIUM",
                    "x1": regions[0]["x1"], "y1": regions[0]["y1"],
                    "x2": regions[0]["x2"], "y2": regions[0]["y2"],
                    "region": "text",
                })

    return errors

# ── Main Analysis Pipeline ────────────────────────────────────────────────

def analyze_drawing_image(img):
    """Run all checks on a single drawing image. Returns list of errors."""
    h, w = img.shape[:2]
    all_errors = []

    # Step 1: Extract text with OCR
    print("      [1/6] Extracting text (OCR)...", end=" ", flush=True)
    text_regions = extract_text_regions(img)
    print(f"found {len(text_regions)} text regions")

    # Step 2: Detect lines
    print("      [2/6] Analyzing lines...", end=" ", flush=True)
    lines = detect_lines(img)
    print(f"found {len(lines)} line segments")

    # Step 3: Detect border and title block
    print("      [3/6] Checking border & title block...", end=" ", flush=True)
    border = detect_drawing_border(img)
    title_block = detect_title_block_region(img, border)
    print("done")

    # Step 4: Run legacy checks
    print("      [4/6] Running legacy checks...", end=" ", flush=True)

    # Legacy checks
    all_errors.extend(check_border_frame(img, border))
    all_errors.extend(check_title_block(text_regions, title_block, h, w))
    all_errors.extend(check_dimensions(text_regions, h, w))
    all_errors.extend(check_dimension_overlap(text_regions, h, w))
    all_errors.extend(check_line_quality(img, lines))
    all_errors.extend(check_views_and_sections(text_regions, h, w))
    all_errors.extend(check_duplicate_text(text_regions, h, w))

    print(f"found {len(all_errors)} legacy issue(s)")

    # Step 5: Run E1-E9 + Name Repeated error checks
    print("      [5/6] Running core error checks...", end=" ", flush=True)
    e_count_before = len(all_errors)

    # E1: Dimension not centre aligned
    all_errors.extend(check_E1_arrow_inverse(text_regions, lines, h, w))
    # E2: Centre line missing/misaligned
    all_errors.extend(check_E2_center_aligned(img, lines, h, w))
    # E3: View projection not aligned
    all_errors.extend(check_E3_view_alignment(text_regions, border, h, w))
    # E4: Hole centre dimensions
    all_errors.extend(check_E4_hole_center(img, text_regions, lines, h, w))
    # E5: Tolerance missing/wrong
    all_errors.extend(check_E5_tolerance(text_regions, title_block, h, w))
    # E6: Bubble / balloon issues
    all_errors.extend(check_E6_bubbles(img, text_regions, h, w))
    # E7: Decimal inconsistency
    all_errors.extend(check_E7_decimal(text_regions, title_block, h, w))
    # E8: Delimiter inconsistency
    all_errors.extend(check_E8_delimiter(text_regions, title_block, h, w))
    # E9: Sheet number missing
    all_errors.extend(check_E9_sheet_number(text_regions, title_block, h, w))
    # E10: Name/label repeated
    all_errors.extend(check_E10_name_repeated(text_regions, title_block, h, w))

    e_count_new = len(all_errors) - e_count_before
    print(f"found {e_count_new} core issue(s)")

    # Step 6: Advanced checks (GD&T, surface finish, threads, BOM, scale, custom rules)
    if HAS_ADVANCED:
        print("      [6/9] Running advanced checks...", end=" ", flush=True)
        adv_before = len(all_errors)
        all_errors.extend(adv.check_gdt(text_regions, title_block, h, w, is_in_region))
        all_errors.extend(adv.check_surface_finish(text_regions, h, w))
        all_errors.extend(adv.check_weld_symbols(text_regions, h, w))
        all_errors.extend(adv.check_thread_callouts(text_regions, h, w))
        all_errors.extend(adv.check_bom_balloons(text_regions, h, w))
        all_errors.extend(adv.verify_scale(
            text_regions, lines, title_block, h, w, is_in_region))
        all_errors.extend(adv.apply_custom_rules(
            text_regions, title_block, all_errors, h, w, is_in_region))
        adv_count = len(all_errors) - adv_before
        print(f"found {adv_count} advanced issue(s)")

        # Step 7: Confidence scoring + auto-fix suggestions
        print("      [7/9] Scoring & fix suggestions...", end=" ", flush=True)
        adv.add_confidence_scores(all_errors, text_regions, h, w)
        adv.add_fix_suggestions(all_errors, text_regions, h, w)
        print("done")

        # Step 8: Natural language descriptions + grouping
        print("      [8/9] Enhancing descriptions...", end=" ", flush=True)
        adv.enhance_descriptions(all_errors, h, w)
        adv.group_related_errors(all_errors, h, w)
        print("done")

    # Step 9: Assign IDs and deduplicate
    step_num = "9/9" if HAS_ADVANCED else "6/6"
    print(f"      [{step_num}] Finalizing results...", end=" ", flush=True)

    # Deduplicate errors that are very close together with same category
    deduped = []
    for err in all_errors:
        is_dup = False
        for existing in deduped:
            if (err["category"] == existing["category"] and
                abs(err["x1"] - existing["x1"]) < w * 0.05 and
                abs(err["y1"] - existing["y1"]) < h * 0.05):
                is_dup = True
                break
        if not is_dup:
            deduped.append(err)

    # Assign sequential IDs
    for i, err in enumerate(deduped, 1):
        err["error_id"] = i

    high = sum(1 for e in deduped if e["severity"] == "HIGH")
    med = sum(1 for e in deduped if e["severity"] == "MEDIUM")
    low = sum(1 for e in deduped if e["severity"] == "LOW")
    print(f"HIGH:{high} MEDIUM:{med} LOW:{low}")

    return deduped


# ── Drawing Overlay Functions ─────────────────────────────────────────────

SEVERITY_COLORS = {
    "HIGH": (220, 40, 40),
    "MEDIUM": (230, 150, 0),
    "LOW": (30, 120, 220),
}

SEVERITY_BG = {
    "HIGH": (220, 40, 40, 50),
    "MEDIUM": (230, 150, 0, 40),
    "LOW": (30, 120, 220, 35),
}


def get_font(size):
    """Get a font, with fallback."""
    font_paths = [
        "C:/Windows/Fonts/arialbd.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/calibrib.ttf",
    ]
    for fp in font_paths:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


def draw_error_overlays(cv2_img, errors):
    """Draw error markers on the image. Returns PIL Image."""
    # Convert to PIL
    rgb = cv2.cvtColor(cv2_img, cv2.COLOR_BGR2RGB)
    img = Image.fromarray(rgb).convert("RGBA")
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    w, h = img.size
    font_label = get_font(max(14, int(h * 0.012)))
    font_desc = get_font(max(11, int(h * 0.009)))
    font_id = get_font(max(18, int(h * 0.015)))

    for err in errors:
        severity = err.get("severity", "MEDIUM")
        color = SEVERITY_COLORS.get(severity, (230, 150, 0))
        bg_color = SEVERITY_BG.get(severity, (230, 150, 0, 40))
        eid = err.get("error_id", "?")

        x1 = max(0, err["x1"])
        y1 = max(0, err["y1"])
        x2 = min(w, err["x2"])
        y2 = min(h, err["y2"])

        # Add some padding
        pad = max(5, int(min(w, h) * 0.005))
        x1 = max(0, x1 - pad)
        y1 = max(0, y1 - pad)
        x2 = min(w, x2 + pad)
        y2 = min(h, y2 + pad)

        # Semi-transparent fill
        draw.rectangle([x1, y1, x2, y2], fill=bg_color)

        # Border (3px)
        for offset in range(3):
            draw.rectangle(
                [x1 + offset, y1 + offset, x2 - offset, y2 - offset],
                outline=color + (200,)
            )

        # Error ID circle
        circle_r = max(14, int(h * 0.014))
        cx, cy = x1 + circle_r + 3, y1 + circle_r + 3
        draw.ellipse(
            [cx - circle_r, cy - circle_r, cx + circle_r, cy + circle_r],
            fill=color + (230,), outline=(255, 255, 255, 230), width=2
        )
        id_text = str(eid)
        bbox = draw.textbbox((0, 0), id_text, font=font_id)
        tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
        draw.text((cx - tw // 2, cy - th // 2 - 1), id_text,
                  fill=(255, 255, 255, 255), font=font_id)

        # Label below box
        label = f"[{severity}] {err.get('category', 'ERROR')}"
        lbbox = draw.textbbox((0, 0), label, font=font_label)
        lw, lh = lbbox[2] - lbbox[0], lbbox[3] - lbbox[1]

        label_y = y2 + 4
        if label_y + lh + 20 > h:
            label_y = y1 - lh - 22
        label_x = x1

        draw.rectangle([label_x - 2, label_y - 1, label_x + lw + 6, label_y + lh + 3],
                       fill=color + (210,))
        draw.text((label_x + 2, label_y), label, fill=(255, 255, 255, 255), font=font_label)

        # Description
        desc = err.get("description", "")
        desc_y = label_y + lh + 5
        max_chars = max(30, int((x2 - x1 + 100) / max(1, font_desc.size * 0.55)))
        lines = []
        words = desc.split()
        line = ""
        for word in words:
            if len(line + " " + word) > max_chars:
                lines.append(line)
                line = word
            else:
                line = (line + " " + word).strip()
        if line:
            lines.append(line)

        for dl in lines[:3]:
            dbbox = draw.textbbox((0, 0), dl, font=font_desc)
            dw, dh = dbbox[2] - dbbox[0], dbbox[3] - dbbox[1]
            if desc_y + dh < h:
                draw.rectangle([label_x - 2, desc_y - 1, label_x + dw + 6, desc_y + dh + 2],
                               fill=(0, 0, 0, 180))
                draw.text((label_x + 2, desc_y), dl, fill=(255, 255, 255, 240), font=font_desc)
                desc_y += dh + 3

    result = Image.alpha_composite(img, overlay)
    return result.convert("RGB")


def draw_legend(img, errors, filename=""):
    """Draw summary legend bar at bottom."""
    if not errors:
        return img

    w, h = img.size
    legend_h = max(80, int(h * 0.055))
    font_title = get_font(max(16, int(legend_h * 0.22)))
    font_text = get_font(max(12, int(legend_h * 0.16)))

    new_img = Image.new("RGB", (w, h + legend_h), (40, 40, 50))
    new_img.paste(img, (0, 0))
    draw = ImageDraw.Draw(new_img)

    high = sum(1 for e in errors if e["severity"] == "HIGH")
    med = sum(1 for e in errors if e["severity"] == "MEDIUM")
    low = sum(1 for e in errors if e["severity"] == "LOW")

    title = f"DRAWING CHECK  |  {filename}  |  Errors: {len(errors)}  (HIGH: {high}  MEDIUM: {med}  LOW: {low})"
    draw.text((15, h + 8), title, fill=(255, 255, 255), font=font_title)

    # Category summary
    cats = {}
    for e in errors:
        cats[e["category"]] = cats.get(e["category"], 0) + 1
    cat_text = "  |  ".join(f"{k}: {v}" for k, v in cats.items())
    if len(cat_text) > int(w / (font_text.size * 0.55)):
        cat_text = cat_text[:int(w / (font_text.size * 0.55)) - 3] + "..."
    draw.text((15, h + 10 + int(legend_h * 0.4)), cat_text, fill=(200, 200, 210), font=font_text)

    # Color key
    lx = w - 350
    ly = h + legend_h - int(legend_h * 0.35)
    for label, clr in [("HIGH", (220, 40, 40)), ("MEDIUM", (230, 150, 0)), ("LOW", (30, 120, 220))]:
        draw.rectangle([lx, ly, lx + 14, ly + 14], fill=clr)
        draw.text((lx + 20, ly - 1), label, fill=(255, 255, 255), font=font_text)
        lx += 110

    return new_img


def save_overlay_pdf(error_dir, filename, page_images):
    """Save all overlay page images as a single PDF file.

    Args:
        error_dir:   Path to output directory
        filename:    Base filename (without extension)
        page_images: List of PIL Image objects (one per page)
    """
    if not page_images:
        return None

    pdf_path = error_dir / f"{filename}_checked.pdf"

    # Convert all pages to RGB (PDF doesn't support RGBA)
    rgb_pages = []
    for img in page_images:
        if img.mode != "RGB":
            img = img.convert("RGB")
        rgb_pages.append(img)

    # Save first page, append the rest
    rgb_pages[0].save(
        str(pdf_path), "PDF",
        save_all=True,
        append_images=rgb_pages[1:] if len(rgb_pages) > 1 else [],
        resolution=DPI,
    )

    return pdf_path


def save_error_report(error_dir, filename, page_errors):
    """Save a combined text report for all pages.

    Args:
        error_dir:   Output directory
        filename:    Base filename
        page_errors: List of (page_num, errors_list) tuples
    """
    report_path = error_dir / f"{filename}_report.txt"

    all_errors = []
    for _, errs in page_errors:
        all_errors.extend(errs)

    with open(report_path, "w", encoding="utf-8") as f:
        f.write("DRAWING CHECK REPORT\n")
        f.write("=" * 60 + "\n")
        f.write(f"File: {filename}\n")
        f.write(f"Date: {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Pages: {len(page_errors)}\n")
        f.write("=" * 60 + "\n\n")

        high = sum(1 for e in all_errors if e["severity"] == "HIGH")
        med = sum(1 for e in all_errors if e["severity"] == "MEDIUM")
        low = sum(1 for e in all_errors if e["severity"] == "LOW")

        f.write(f"Total Errors: {len(all_errors)}\n")
        f.write(f"  HIGH:   {high}\n")
        f.write(f"  MEDIUM: {med}\n")
        f.write(f"  LOW:    {low}\n\n")

        for page_num, errors in page_errors:
            f.write("=" * 60 + "\n")
            f.write(f"  PAGE {page_num}\n")
            f.write("=" * 60 + "\n")

            if not errors:
                f.write("  No errors found on this page.\n\n")
                continue

            for err in errors:
                f.write(f"\nError #{err['error_id']} [{err['severity']}]\n")
                f.write(f"  Category:    {err['category']}\n")
                f.write(f"  Description: {err['description']}\n")
                f.write("-" * 60 + "\n")

            f.write("\n")

    print(f"      -> {report_path.name}")
    return report_path


# ── Main ──────────────────────────────────────────────────────────────────

def main():
    print()
    print("=" * 60)
    print("  DRAWING CHECKING AUTOMATION TOOL")
    print("  Fully Local - No API Key Required")
    print("  Standards: ISO 128, ASME Y14.5, ISO 7200")
    print("  Error Checks: 25+ Automated Checks + GD&T + Advanced")
    if HAS_ADVANCED:
        print("  Advanced: GD&T, Surface Finish, Threads, BOM, Custom Rules")
    print("=" * 60)
    print()

    # Load trained model if available
    load_trained_model()

    # Save default custom rules template if not exists
    if HAS_ADVANCED:
        rules_path = SCRIPT_DIR / "custom_rules.json"
        if not rules_path.exists():
            adv.save_default_rules(rules_path)
            print("[INFO] Created custom_rules.json — edit to add your own rules")
    print()

    # Find drawing folders
    folders = find_drawing_folders(SCRIPT_DIR)

    if not folders:
        print(f"ERROR: No '{PRIMARY_FOLDER_NAME}' folder found!")
        print(f"Create a '{PRIMARY_FOLDER_NAME}' folder and put your drawings in it.")
        input("\nPress Enter to exit...")
        sys.exit(1)

    total_files = 0
    total_errors_found = 0
    batch_results = []
    file_fingerprints = {}  # For duplicate detection

    # Save default config if not exists
    if HAS_ADVANCED:
        adv.save_default_config()

    for primary_dir, error_dir in folders:
        # Clear old results before running
        if error_dir.exists():
            for old_file in error_dir.iterdir():
                if old_file.is_file():
                    old_file.unlink()
            print(f"  Cleared old results from: {error_dir}")
        error_dir.mkdir(parents=True, exist_ok=True)
        files = get_drawing_files(primary_dir)

        if not files:
            print(f"No drawing files found in: {primary_dir}")
            continue

        print(f"Folder: {primary_dir}")
        print(f"  Found {len(files)} drawing(s)")
        print(f"  Output: {error_dir}")
        print()

        for file_path in files:
            total_files += 1
            fname = file_path.stem
            ext = file_path.suffix.lower()

            print(f"  [{total_files}] {file_path.name}")

            # ── Process file based on type ──
            images_to_analyze = []  # List of (page_label, cv2_image)

            if ext == ".pdf":
                num_pages = pdf_page_count(file_path)
                print(f"      PDF: {num_pages} page(s)")
                for pi in range(num_pages):
                    images_to_analyze.append((f"Page {pi+1}", pdf_page_to_cv2(file_path, pi)))

            elif ext in CAD_EXTENSIONS:
                print(f"      CAD format: {ext}")
                cad_pages = load_cad_file(file_path)
                if not cad_pages:
                    print(f"      [SKIP] Could not convert {file_path.name}")
                    continue
                print(f"      Converted: {len(cad_pages)} page(s)")
                images_to_analyze = cad_pages

            elif ext in IMAGE_EXTENSIONS:
                images_to_analyze = [("Drawing", load_image(file_path))]

            else:
                print(f"      [SKIP] Unsupported format: {ext}")
                continue

            # ── Analyze all pages ──
            pdf_overlay_pages = []
            all_page_errors = []
            all_dimensions = []
            file_errors_total = 0
            standard_info = {"standard": "N/A", "confidence": 0}

            for page_idx, (page_label, img) in enumerate(images_to_analyze):
                page_num = page_idx + 1
                print(f"    --- {page_label} ---")

                errors = analyze_drawing_image(img)
                file_errors_total += len(errors)
                total_errors_found += len(errors)
                all_page_errors.append((page_num, errors))

                marked = draw_error_overlays(img, errors)
                marked = draw_legend(marked, errors, f"{fname} ({page_label})")
                pdf_overlay_pages.append(marked)

                # Extract dimensions for CSV (advanced)
                if HAS_ADVANCED:
                    text_regions = extract_text_regions(img)
                    border = detect_drawing_border(img)
                    title_block = detect_title_block_region(img, border)
                    dims = adv.extract_dimensions(
                        text_regions, title_block, is_in_region, page_num)
                    all_dimensions.extend(dims)

                    # Detect standard (on first page only)
                    if page_idx == 0:
                        standard_info = adv.detect_drawing_standard(
                            text_regions, title_block, is_in_region)

            # ── Save outputs ──
            # 1. Error overlay PDF
            pdf_out = save_overlay_pdf(error_dir, fname, pdf_overlay_pages)
            if pdf_out:
                print(f"      -> {pdf_out.name}")

            # 2. Text report
            save_error_report(error_dir, fname, all_page_errors)

            # ── Advanced outputs ──
            if HAS_ADVANCED:
                all_errs = [e for _, errs in all_page_errors for e in errs]
                config = adv.load_config()

                # 3. Severity filter
                min_sev = config.get("min_severity", "LOW")
                if min_sev != "LOW":
                    filtered = adv.filter_by_severity(all_errs, min_sev)
                    print(f"      Severity filter ({min_sev}+): {len(all_errs)} -> {len(filtered)} errors")

                # 4. Drawing score
                score = adv.calculate_drawing_score(all_errs)
                grade = adv.get_score_grade(score)
                print(f"      Score: {score}/100 (Grade {grade})")

                # 5. Dimension extraction CSV
                if all_dimensions:
                    csv_path = error_dir / f"{fname}_dimensions.csv"
                    adv.save_dimensions_csv(all_dimensions, csv_path)
                    print(f"      -> {csv_path.name} ({len(all_dimensions)} dims)")

                # 6. FAI report
                if all_dimensions:
                    fai_path = error_dir / f"{fname}_FAI_report.csv"
                    adv.generate_fai_report(all_dimensions, file_path.name, fai_path)
                    print(f"      -> {fai_path.name}")

                # 7. Heatmap PDF
                if images_to_analyze:
                    heatmap_pages = []
                    page_error_map = {pn: errs for pn, errs in all_page_errors}
                    for pi, (pl, img_page) in enumerate(images_to_analyze):
                        p_errs = page_error_map.get(pi + 1, [])
                        hm = adv.generate_heatmap(img_page, p_errs)
                        heatmap_pages.append(hm)
                    heatmap_path = error_dir / f"{fname}_heatmap.pdf"
                    if heatmap_pages:
                        rgb_hm = [p.convert("RGB") if p.mode != "RGB" else p for p in heatmap_pages]
                        rgb_hm[0].save(str(heatmap_path), "PDF", save_all=True,
                                       append_images=rgb_hm[1:] if len(rgb_hm) > 1 else [],
                                       resolution=DPI)
                        print(f"      -> {heatmap_path.name}")

                # 8. Compliance certificate
                cert_path = error_dir / f"{fname}_certificate.pdf"
                adv.generate_compliance_certificate(
                    file_path.name, all_errs, standard_info,
                    cert_path, page_count=len(images_to_analyze))
                print(f"      -> {cert_path.name}")

                # 9. Annotation layer (transparent PNG)
                if images_to_analyze:
                    h0, w0 = images_to_analyze[0][1].shape[:2]
                    layer_path = error_dir / f"{fname}_annotations.png"
                    adv.export_annotation_layer(all_errs, h0, w0, layer_path)
                    print(f"      -> {layer_path.name}")

                # 10. JSON results (for API/CLI integration)
                json_path = error_dir / f"{fname}_results.json"
                json_data = adv.format_results_json(
                    all_errs, file_path.name, score, standard_info, all_dimensions)
                with open(json_path, "w", encoding="utf-8") as jf:
                    json.dump(json_data, jf, indent=2, ensure_ascii=False)
                print(f"      -> {json_path.name}")

                # 11. Standard detection
                if standard_info["standard"] != "N/A":
                    print(f"      Standard: {standard_info['standard']} "
                          f"({standard_info['confidence']:.0%})")

                # 12. Audit trail
                adv.log_audit_entry(file_path.name, all_errs, score,
                                    standard_info.get("standard", "N/A"), error_dir)

                # 13. Duplicate fingerprint
                if images_to_analyze:
                    fp = adv.compute_drawing_fingerprint(images_to_analyze[0][1])
                    file_fingerprints[file_path.name] = fp

                # 14. Dark mode overlay (optional)
                if config.get("dark_mode"):
                    dark_pages = [adv.apply_dark_mode(p) for p in pdf_overlay_pages]
                    dark_path = error_dir / f"{fname}_checked_dark.pdf"
                    rgb_dk = [p.convert("RGB") for p in dark_pages]
                    rgb_dk[0].save(str(dark_path), "PDF", save_all=True,
                                   append_images=rgb_dk[1:] if len(rgb_dk) > 1 else [],
                                   resolution=DPI)
                    print(f"      -> {dark_path.name}")

                # 15. Email report (if configured)
                if config.get("email", {}).get("enabled"):
                    attachments = [
                        str(error_dir / f"{fname}_checked.pdf"),
                        str(error_dir / f"{fname}_report.txt"),
                        str(cert_path),
                    ]
                    subject = f"Drawing Check: {file_path.name} — Score {score}/100 ({grade})"
                    body = (f"Drawing: {file_path.name}\n"
                            f"Score: {score}/100 (Grade {grade})\n"
                            f"Errors: {len(all_errs)} (HIGH:{sum(1 for e in all_errs if e.get('severity')=='HIGH')} "
                            f"MED:{sum(1 for e in all_errs if e.get('severity')=='MEDIUM')} "
                            f"LOW:{sum(1 for e in all_errs if e.get('severity')=='LOW')})\n"
                            f"Standard: {standard_info.get('standard', 'N/A')}\n")
                    if adv.send_email_report(subject, body, attachments, config):
                        print(f"      -> Email sent")

                # Collect for batch
                cats = Counter(e["category"] for e in all_errs)
                sevs = Counter(e["severity"] for e in all_errs)
                batch_results.append({
                    "filename": file_path.name,
                    "pages": len(images_to_analyze),
                    "total_errors": file_errors_total,
                    "errors_by_category": dict(cats),
                    "severity_counts": dict(sevs),
                    "standard": standard_info.get("standard", "N/A"),
                    "score": score,
                    "grade": grade,
                })
            else:
                batch_results.append({
                    "filename": file_path.name,
                    "pages": len(images_to_analyze),
                    "total_errors": file_errors_total,
                    "errors_by_category": {},
                    "severity_counts": {},
                    "standard": "N/A",
                })

            print()

    # ── Batch summary ──
    if HAS_ADVANCED and batch_results:
        for primary_dir, error_dir in folders:
            if error_dir.exists():
                summary_path = error_dir / "_BATCH_SUMMARY.csv"
                adv.generate_batch_summary(batch_results, summary_path)
                print(f"  Batch summary: {summary_path}")

    # ── Duplicate detection ──
    if HAS_ADVANCED and file_fingerprints:
        dups = adv.detect_duplicates(file_fingerprints)
        if dups:
            print()
            print("  WARNING: Possible duplicate drawings detected:")
            for group in dups:
                print(f"    -> {', '.join(group)}")

    print()
    print("=" * 60)
    print(f"  DONE! Checked {total_files} file(s)")
    print(f"  Total errors found: {total_errors_found}")
    print(f"  Results saved to '{ERROR_FOLDER_NAME}' folder")
    if HAS_ADVANCED:
        print(f"  Outputs per file:")
        print(f"    _checked.pdf      Error overlay")
        print(f"    _report.txt       Error list + fix suggestions")
        print(f"    _dimensions.csv   Dimensions (Excel-ready)")
        print(f"    _FAI_report.csv   First Article Inspection")
        print(f"    _heatmap.pdf      Error density heatmap")
        print(f"    _certificate.pdf  Compliance certificate")
        print(f"    _annotations.png  Transparent overlay layer")
        print(f"    _results.json     Machine-readable (API/CLI)")
        print(f"  Batch: _BATCH_SUMMARY.csv + audit_log.json")
    print("=" * 60)
    print()
    try:
        input("Press Enter to exit...")
    except EOFError:
        pass


if __name__ == "__main__":
    main()
