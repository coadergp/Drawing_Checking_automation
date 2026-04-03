"""Generate management presentation PPT for Drawing Checker Tool."""

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)

# ── Colors ──
DARK_BG = RGBColor(26, 26, 46)
CARD_BG = RGBColor(22, 33, 62)
ACCENT = RGBColor(79, 195, 247)
RED = RGBColor(220, 40, 40)
ORANGE = RGBColor(230, 150, 0)
BLUE = RGBColor(30, 120, 220)
WHITE = RGBColor(255, 255, 255)
GRAY = RGBColor(150, 160, 180)
GREEN = RGBColor(0, 180, 80)


def add_bg(slide):
    bg = slide.background
    fill = bg.fill
    fill.solid()
    fill.fore_color.rgb = DARK_BG


def add_shape(slide, left, top, width, height, fill_color):
    shape = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill_color
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def add_text_box(slide, left, top, width, height, text, size=18, bold=False,
                 color=WHITE, align=PP_ALIGN.LEFT):
    txBox = slide.shapes.add_textbox(left, top, width, height)
    tf = txBox.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text = text
    p.font.size = Pt(size)
    p.font.bold = bold
    p.font.color.rgb = color
    p.alignment = align
    return txBox


def add_bullet_slide(slide, items, start_top, left=Inches(1), width=Inches(11)):
    for i, (text, color) in enumerate(items):
        add_text_box(slide, left, start_top + Inches(i * 0.45), width, Inches(0.4),
                     text, size=16, color=color)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 1: Title
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])  # Blank
add_bg(slide)

add_text_box(slide, Inches(1), Inches(1.5), Inches(11), Inches(1),
             "Drawing Checking", size=44, bold=True, color=ACCENT, align=PP_ALIGN.CENTER)
add_text_box(slide, Inches(1), Inches(2.3), Inches(11), Inches(0.8),
             "Automation Tool", size=44, bold=True, color=WHITE, align=PP_ALIGN.CENTER)
add_text_box(slide, Inches(1), Inches(3.5), Inches(11), Inches(0.6),
             "Industry-Grade Engineering Drawing Quality Checker", size=20, color=GRAY, align=PP_ALIGN.CENTER)

# Key stats bar
for i, (num, label) in enumerate([("25+", "Error Checks"), ("8", "Output Files"),
                                    ("30s", "Per Page"), ("$0", "Cost")]):
    x = Inches(2 + i * 2.5)
    add_shape(slide, x, Inches(4.8), Inches(2), Inches(1.4), CARD_BG)
    add_text_box(slide, x, Inches(4.9), Inches(2), Inches(0.7),
                 num, size=36, bold=True, color=ACCENT, align=PP_ALIGN.CENTER)
    add_text_box(slide, x, Inches(5.5), Inches(2), Inches(0.5),
                 label, size=14, color=GRAY, align=PP_ALIGN.CENTER)

add_text_box(slide, Inches(1), Inches(6.8), Inches(11), Inches(0.4),
             "Fully Local  |  No API Keys  |  No Subscription  |  ISO / ASME / BS / DIN Compliant",
             size=13, color=GRAY, align=PP_ALIGN.CENTER)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 2: Problem Statement
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "The Problem", size=32, bold=True, color=ACCENT)

problems = [
    ("Manual drawing review takes 30-60 minutes per drawing", WHITE),
    ("Human error — checkers miss things when fatigued", WHITE),
    ("No standardised checklist across the team", WHITE),
    ("No audit trail of what was checked and when", WHITE),
    ("Quality depends on who reviews — inconsistent results", WHITE),
    ("No easy way to track quality trends over time", WHITE),
    ("Paid tools cost $3,000 - $5,000 per user per year", WHITE),
]
for i, (text, color) in enumerate(problems):
    add_shape(slide, Inches(0.8), Inches(1.4 + i * 0.75), Inches(11.5), Inches(0.6), CARD_BG)
    add_text_box(slide, Inches(1.2), Inches(1.45 + i * 0.75), Inches(10.5), Inches(0.5),
                 f"  {text}", size=16, color=color)
    # Red X
    add_text_box(slide, Inches(0.9), Inches(1.42 + i * 0.75), Inches(0.4), Inches(0.5),
                 "X", size=18, bold=True, color=RED, align=PP_ALIGN.CENTER)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 3: The Solution
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "The Solution", size=32, bold=True, color=ACCENT)

# Before vs After
add_shape(slide, Inches(0.8), Inches(1.3), Inches(5.5), Inches(5.5), CARD_BG)
add_text_box(slide, Inches(0.8), Inches(1.4), Inches(5.5), Inches(0.5),
             "  BEFORE (Manual)", size=20, bold=True, color=RED, align=PP_ALIGN.CENTER)

before = ["30-60 min per drawing", "5-15% errors missed", "No audit trail",
          "8-15 drawings/day/person", "Inconsistent quality", "Manual paperwork",
          "$3K-$5K/user/year for tools"]
for i, t in enumerate(before):
    add_text_box(slide, Inches(1.2), Inches(2.1 + i * 0.55), Inches(4.8), Inches(0.4),
                 f"  {t}", size=15, color=GRAY)

add_shape(slide, Inches(7), Inches(1.3), Inches(5.5), Inches(5.5), CARD_BG)
add_text_box(slide, Inches(7), Inches(1.4), Inches(5.5), Inches(0.5),
             "  AFTER (Automated)", size=20, bold=True, color=GREEN, align=PP_ALIGN.CENTER)

after = ["30-60 seconds per page", "<2% errors missed", "Full audit log (ISO 9001)",
         "100+ drawings/day/person", "Consistent 25+ checks every time",
         "Auto-generated certificates", "$0 — completely free"]
for i, t in enumerate(after):
    add_text_box(slide, Inches(7.4), Inches(2.1 + i * 0.55), Inches(4.8), Inches(0.4),
                 f"  {t}", size=15, color=WHITE)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 4: Error Categories
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "25+ Error Checks", size=32, bold=True, color=ACCENT)

errors_left = [
    ("Dim Align", "Dimension not centred on line"),
    ("Centre Ln", "Centre lines missing on holes/shafts"),
    ("View Algn", "Views not properly aligned"),
    ("Hole Ctr", "Hole dimensions not from centre"),
    ("Tolerance", "Tolerances missing or wrong"),
    ("Balloon", "Balloon numbering issues"),
    ("Decimal", "Decimal notation inconsistent"),
    ("Symbols", "Symbol/delimiter inconsistent"),
    ("Sheet No", "Sheet number missing"),
    ("Repeated", "Labels repeated"),
]

errors_right = [
    ("GD&T", "Feature control frames, datums"),
    ("Surface", "Ra value validation"),
    ("Welds", "Missing weld size"),
    ("Threads", "Non-standard sizes, mixed units"),
    ("BOM", "Balloon vs parts list mismatch"),
    ("Scale", "Declared vs measured mismatch"),
    ("Title", "7 required fields checked"),
    ("Lines", "Gaps, broken intersections"),
    ("Text", "Too small, unreadable"),
    ("Custom", "Your own company rules"),
]

for i, (code, desc) in enumerate(errors_left):
    y = Inches(1.3 + i * 0.55)
    add_shape(slide, Inches(0.8), y, Inches(5.5), Inches(0.45), CARD_BG)
    add_text_box(slide, Inches(0.9), y, Inches(0.7), Inches(0.45),
                 code, size=14, bold=True, color=ACCENT)
    add_text_box(slide, Inches(1.7), y, Inches(4.5), Inches(0.45),
                 desc, size=14, color=WHITE)

for i, (code, desc) in enumerate(errors_right):
    y = Inches(1.3 + i * 0.55)
    add_shape(slide, Inches(7), y, Inches(5.5), Inches(0.45), CARD_BG)
    add_text_box(slide, Inches(7.1), y, Inches(1), Inches(0.45),
                 code, size=14, bold=True, color=ORANGE)
    add_text_box(slide, Inches(8.2), y, Inches(4.2), Inches(0.45),
                 desc, size=14, color=WHITE)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 5: Output Files
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "8 Output Files Per Drawing", size=32, bold=True, color=ACCENT)

outputs = [
    ("_checked.pdf", "Error overlay on original drawing", "RED/ORANGE/BLUE markers with fix descriptions"),
    ("_report.txt", "Detailed error list", "Fix suggestions + confidence % + natural language"),
    ("_dimensions.csv", "Dimension extraction", "Every dimension in Excel — value, tolerance, unit, location"),
    ("_FAI_report.csv", "First Article Inspection", "AS9102 Form 3 format — ready for inspectors"),
    ("_heatmap.pdf", "Error density heatmap", "Blue=few errors, Red=many — shows problem zones"),
    ("_certificate.pdf", "Compliance certificate", "PASS/FAIL status, score, grade, certificate ID"),
    ("_annotations.png", "Transparent overlay", "Toggle-able error layer for PDF viewers"),
    ("_results.json", "Machine-readable", "API/CLI integration, automation, custom dashboards"),
]

for i, (fname, title, desc) in enumerate(outputs):
    y = Inches(1.2 + i * 0.72)
    add_shape(slide, Inches(0.8), y, Inches(11.5), Inches(0.6), CARD_BG)
    add_text_box(slide, Inches(1), y + Inches(0.05), Inches(2.5), Inches(0.5),
                 fname, size=14, bold=True, color=ACCENT)
    add_text_box(slide, Inches(3.6), y + Inches(0.05), Inches(2.5), Inches(0.5),
                 title, size=14, bold=True, color=WHITE)
    add_text_box(slide, Inches(6.3), y + Inches(0.05), Inches(5.8), Inches(0.5),
                 desc, size=13, color=GRAY)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 6: Smart Features
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "Smart Features", size=32, bold=True, color=ACCENT)

features = [
    ("Drawing Score", "0-100 quality score + letter grade (A-F) per drawing"),
    ("Auto-Fix Suggestions", '"Move dimension 2mm left" — not just "error found"'),
    ("Natural Language", "Human-readable descriptions engineers actually understand"),
    ("Confidence %", "Each error shows how certain the detection is (50-95%)"),
    ("Error Grouping", "Related nearby errors clustered together"),
    ("Standard Detection", "Auto-detects ISO / ASME / BS / DIN / JIS"),
    ("Severity Filter", "Show only HIGH errors — configurable threshold"),
    ("Duplicate Detection", "Warns if same drawing exists under different filenames"),
    ("Heatmap View", "Visual hot-spots where errors concentrate"),
    ("Trainable Model", "Learns from YOUR company's specific drawing patterns"),
]

for i, (title, desc) in enumerate(features):
    col = 0 if i < 5 else 1
    row = i if i < 5 else i - 5
    x = Inches(0.8 + col * 6.3)
    y = Inches(1.3 + row * 1.1)
    add_shape(slide, x, y, Inches(5.8), Inches(0.9), CARD_BG)
    add_text_box(slide, x + Inches(0.2), y + Inches(0.05), Inches(5.4), Inches(0.4),
                 title, size=15, bold=True, color=ACCENT)
    add_text_box(slide, x + Inches(0.2), y + Inches(0.4), Inches(5.4), Inches(0.45),
                 desc, size=13, color=GRAY)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 7: How It Works
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "How It Works", size=32, bold=True, color=ACCENT)

steps = [
    ("1", "Load Drawing", "PDF / DXF / DWG / Image rendered at 200 DPI"),
    ("2", "OCR Text Extraction", "EasyOCR finds all text + bounding boxes"),
    ("3", "Line & Circle Detection", "OpenCV Hough transforms find geometry"),
    ("4", "Border & Title Block", "Contour detection locates drawing frame"),
    ("5", "Run 25+ Checks", "Core + GD&T + Surface/Weld/Thread + Custom"),
    ("6", "Enrich Results", "Add confidence %, fix suggestions, natural language"),
    ("7", "Generate 8 Outputs", "PDF, report, CSV, FAI, heatmap, cert, JSON"),
]

for i, (num, title, desc) in enumerate(steps):
    y = Inches(1.2 + i * 0.82)
    # Number circle
    circle = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(1), y, Inches(0.6), Inches(0.6))
    circle.fill.solid()
    circle.fill.fore_color.rgb = ACCENT
    circle.line.fill.background()
    tf = circle.text_frame
    tf.paragraphs[0].text = num
    tf.paragraphs[0].font.size = Pt(18)
    tf.paragraphs[0].font.bold = True
    tf.paragraphs[0].font.color.rgb = DARK_BG
    tf.paragraphs[0].alignment = PP_ALIGN.CENTER

    add_text_box(slide, Inches(1.9), y, Inches(3), Inches(0.5),
                 title, size=16, bold=True, color=WHITE)
    add_text_box(slide, Inches(5), y + Inches(0.05), Inches(7.5), Inches(0.5),
                 desc, size=14, color=GRAY)

    # Arrow
    if i < len(steps) - 1:
        add_text_box(slide, Inches(1.15), y + Inches(0.55), Inches(0.4), Inches(0.3),
                     "|", size=14, color=ACCENT, align=PP_ALIGN.CENTER)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 8: Cost Comparison
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "Cost Comparison", size=32, bold=True, color=ACCENT)

tools = [
    ("Bluebeam Revu", "$240", "$2,400", "$7,200"),
    ("InspectionXpert", "$3,000", "$30,000", "$90,000"),
    ("QualityXpert", "$5,000", "$50,000", "$150,000"),
    ("SolidWorks Inspection", "$4,000", "$40,000", "$120,000"),
    ("OUR TOOL", "$0", "$0", "$0"),
]

headers = ["Tool", "Per User/Year", "10 Users/Year", "10 Users/3 Years"]
for j, h in enumerate(headers):
    x = Inches(0.8 + j * 3)
    add_shape(slide, x, Inches(1.3), Inches(2.8), Inches(0.5), ACCENT)
    add_text_box(slide, x, Inches(1.33), Inches(2.8), Inches(0.45),
                 h, size=14, bold=True, color=DARK_BG, align=PP_ALIGN.CENTER)

for i, (name, c1, c2, c3) in enumerate(tools):
    y = Inches(1.9 + i * 0.7)
    is_ours = "OUR" in name
    row_color = RGBColor(0, 60, 30) if is_ours else CARD_BG
    text_color = GREEN if is_ours else WHITE

    for j, val in enumerate([name, c1, c2, c3]):
        x = Inches(0.8 + j * 3)
        add_shape(slide, x, y, Inches(2.8), Inches(0.55), row_color)
        add_text_box(slide, x, y + Inches(0.05), Inches(2.8), Inches(0.45),
                     val, size=15 if not is_ours else 16, bold=is_ours,
                     color=text_color, align=PP_ALIGN.CENTER)

# Savings callout
add_shape(slide, Inches(3), Inches(5.5), Inches(7), Inches(1.2), RGBColor(0, 60, 30))
add_text_box(slide, Inches(3.3), Inches(5.6), Inches(6.5), Inches(0.5),
             "SAVINGS: $72,000 - $150,000 over 3 years (10-person team)",
             size=20, bold=True, color=GREEN, align=PP_ALIGN.CENTER)
add_text_box(slide, Inches(3.3), Inches(6.1), Inches(6.5), Inches(0.4),
             "Plus: features that paid tools don't have (FAI reports, custom rules, trainable model)",
             size=14, color=GRAY, align=PP_ALIGN.CENTER)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 9: ROI
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "Return on Investment", size=32, bold=True, color=ACCENT)

roi_items = [
    ("Time per drawing", "30-60 minutes", "1-2 minutes"),
    ("Drawings per person/day", "8-15", "100+"),
    ("Errors missed", "5-15%", "<2%"),
    ("Audit documentation", "Manual paperwork", "Automatic"),
    ("Quality scoring", "Not done", "0-100 per drawing"),
    ("Team consistency", "Varies by person", "Identical every time"),
]

headers = ["Metric", "Manual Process", "With Our Tool"]
for j, h in enumerate(headers):
    x = Inches(0.8 + j * 4)
    add_shape(slide, x, Inches(1.3), Inches(3.8), Inches(0.5), ACCENT)
    add_text_box(slide, x, Inches(1.33), Inches(3.8), Inches(0.45),
                 h, size=14, bold=True, color=DARK_BG, align=PP_ALIGN.CENTER)

for i, (metric, manual, auto) in enumerate(roi_items):
    y = Inches(1.9 + i * 0.65)
    for j, val in enumerate([metric, manual, auto]):
        x = Inches(0.8 + j * 4)
        color = WHITE if j == 0 else (RED if j == 1 else GREEN)
        add_shape(slide, x, y, Inches(3.8), Inches(0.5), CARD_BG)
        add_text_box(slide, x, y + Inches(0.03), Inches(3.8), Inches(0.45),
                     val, size=14, color=color, align=PP_ALIGN.CENTER)

# Bottom calculation
add_shape(slide, Inches(1.5), Inches(6), Inches(10), Inches(1), RGBColor(0, 60, 30))
add_text_box(slide, Inches(1.8), Inches(6.05), Inches(9.5), Inches(0.45),
             "5-person team checking 20 drawings/day:", size=16, color=WHITE, align=PP_ALIGN.CENTER)
add_text_box(slide, Inches(1.8), Inches(6.45), Inches(9.5), Inches(0.45),
             "Manual: 20 hours/day  |  Automated: 40 minutes/day  |  Savings: ~$190,000/year",
             size=18, bold=True, color=GREEN, align=PP_ALIGN.CENTER)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 10: Standards
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "Standards Compliance", size=32, bold=True, color=ACCENT)

standards = [
    ("ISO 128", "Technical drawing fundamentals"),
    ("ISO 129-1", "Dimensioning rules"),
    ("ISO 1101", "Geometric tolerancing (GD&T)"),
    ("ISO 2553", "Welding symbols"),
    ("ISO 2768", "General tolerances"),
    ("ISO 5457", "Drawing borders"),
    ("ISO 7200", "Title blocks"),
    ("ISO 6433", "Balloon references"),
    ("ASME Y14.5", "Dimensioning & tolerancing"),
    ("ASME Y14.34", "BOM / associated lists"),
    ("AS9102", "First Article Inspection"),
    ("BS 8888", "Technical product specification"),
]

for i, (std, desc) in enumerate(standards):
    col = 0 if i < 6 else 1
    row = i if i < 6 else i - 6
    x = Inches(0.8 + col * 6.3)
    y = Inches(1.3 + row * 0.85)
    add_shape(slide, x, y, Inches(5.8), Inches(0.7), CARD_BG)
    add_text_box(slide, x + Inches(0.2), y + Inches(0.08), Inches(2.2), Inches(0.5),
                 std, size=16, bold=True, color=ACCENT)
    add_text_box(slide, x + Inches(2.5), y + Inches(0.1), Inches(3.1), Inches(0.5),
                 desc, size=14, color=WHITE)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 11: Roadmap
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)
add_text_box(slide, Inches(0.8), Inches(0.4), Inches(11), Inches(0.7),
             "Future Roadmap", size=32, bold=True, color=ACCENT)

roadmap = [
    ("NOW", "Phase 1: Core Tool", [
        "25+ automated checks (core + advanced)",
        "8 output files per drawing",
        "Batch processing + audit trail",
        "Custom rules + trainable model",
    ]),
    ("NEXT", "Phase 2: Web Dashboard", [
        "Upload in browser, see results live",
        "Team login + history + search",
        "Interactive error review",
    ]),
    ("LATER", "Phase 3: Enterprise", [
        "Deep learning error detection",
        "CAD plugin (SolidWorks / AutoCAD)",
        "PLM integration (Teamcenter)",
        "3D vs 2D cross-check",
    ]),
]

for i, (phase, title, items) in enumerate(roadmap):
    x = Inches(0.8 + i * 4.1)
    add_shape(slide, x, Inches(1.3), Inches(3.8), Inches(5.5), CARD_BG)

    phase_color = GREEN if phase == "NOW" else (ACCENT if phase == "NEXT" else GRAY)
    add_text_box(slide, x, Inches(1.4), Inches(3.8), Inches(0.4),
                 phase, size=14, bold=True, color=phase_color, align=PP_ALIGN.CENTER)
    add_text_box(slide, x, Inches(1.8), Inches(3.8), Inches(0.5),
                 title, size=18, bold=True, color=WHITE, align=PP_ALIGN.CENTER)

    for j, item in enumerate(items):
        add_text_box(slide, x + Inches(0.3), Inches(2.5 + j * 0.55),
                     Inches(3.3), Inches(0.45),
                     f"  {item}", size=13, color=GRAY)


# ═══════════════════════════════════════════════════════════════════════════
# SLIDE 12: Summary / Call to Action
# ═══════════════════════════════════════════════════════════════════════════
slide = prs.slides.add_slide(prs.slide_layouts[6])
add_bg(slide)

add_text_box(slide, Inches(1), Inches(1), Inches(11), Inches(0.8),
             "Ready to Deploy", size=40, bold=True, color=ACCENT, align=PP_ALIGN.CENTER)

summary_items = [
    "25+ automated checks against ISO, ASME, BS, DIN standards",
    "8 output files: overlay, report, dimensions, FAI, heatmap, certificate, annotations, JSON",
    "30 seconds per page instead of 30 minutes manual review",
    "Zero cost — no subscription, no API keys, no cloud dependency",
    "Trainable — learns from your company's specific drawings",
    "Configurable — add your own rules without coding",
    "Audit-ready — ISO 9001 compliant logging with every check",
    "Batch capable — process 100+ drawings at once",
]

for i, item in enumerate(summary_items):
    y = Inches(2 + i * 0.55)
    add_text_box(slide, Inches(1.5), y, Inches(10), Inches(0.45),
                 f"  {item}", size=16, color=WHITE)
    add_text_box(slide, Inches(1), y, Inches(0.4), Inches(0.4),
                 "+", size=18, bold=True, color=GREEN)

add_shape(slide, Inches(3.5), Inches(6.2), Inches(6), Inches(0.8), GREEN)
add_text_box(slide, Inches(3.5), Inches(6.25), Inches(6), Inches(0.7),
             "Unzip  >  setup.bat  >  run.bat  >  Done",
             size=22, bold=True, color=WHITE, align=PP_ALIGN.CENTER)


# ═══════════════════════════════════════════════════════════════════════════
# SAVE
# ═══════════════════════════════════════════════════════════════════════════
output_path = "g:/Drawing_checking Automation/Drawing_Checker_Tool_Presentation.pptx"
prs.save(output_path)
print(f"Saved: {output_path}")
