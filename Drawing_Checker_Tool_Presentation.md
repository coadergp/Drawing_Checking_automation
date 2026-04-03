# Drawing Checking Automation Tool
## Management Presentation Document

---

## Executive Summary

The Drawing Checking Automation Tool is a locally-installed software that **automatically inspects engineering drawings** for errors against international standards (ISO, ASME, BS, DIN). It replaces hours of manual drawing review with a 30-second automated check per page.

- **25+ automated error checks** across descriptive categories
- **8 output files per drawing** including compliance certificates
- **Zero recurring cost** — no subscriptions, no API keys, no cloud
- **Supports all major formats** — PDF, DXF, DWG, STEP, STL, and images
- **Trainable** — learns from your company's specific drawings

---

## Problem Statement

| Current Process | With This Tool |
|---|---|
| Manual drawing review: 30-60 min per drawing | Automated: 30-60 seconds per page |
| Human error — checkers miss things when tired | Consistent — same checks every time |
| No standardised checklist across team | 25+ checks applied uniformly |
| No audit trail of what was checked | Full audit log (ISO 9001 ready) |
| Results depend on who reviews | Objective scoring: 0-100 per drawing |
| No easy way to track quality trends | Batch summary CSV for trend analysis |
| Paid tools cost $3,000-$5,000/year/user | One-time setup, zero cost |

---

## What It Checks

### Core Error Detection

| Category | What It Catches |
|---|---|
| Dimension Alignment | Dimension text not centred on dimension line |
| Centre Line | Missing centre lines on holes, shafts, arcs |
| View Alignment | Orthographic views not properly aligned |
| Hole Centre | Dimensions not picked from hole centre point |
| Tolerance | Missing general tolerance note, no tolerances on dims |
| Balloon | Non-sequential numbering, gaps, duplicates |
| Decimal Notation | Inconsistent decimal places, mixed separators (. vs ,) |
| Symbol Notation | Mixed diameter symbols (O vs DIA), wrong multiply sign |
| Sheet Number | Missing "Sheet X of Y" in title block |
| Repeated Label | Duplicate view, section, or detail labels |

### Advanced Checks

| Category | What It Catches |
|---|---|
| GD&T Validation | Incomplete feature control frames, missing datum references |
| Title Block | Missing drawing number, revision, scale, date, material, projection, tolerances |
| Surface Finish | Unreasonable Ra values, inconsistent callouts |
| Weld Symbols | Missing weld size specifications |
| Thread Callouts | Non-standard metric sizes, mixed metric/imperial |
| BOM Cross-Check | Balloon numbers that don't match parts list |
| Scale Verification | Declared scale vs actual measured distances |
| Line Quality | Broken lines, gaps at intersections |
| Text Readability | Text too small, unclear/unreadable annotations |
| Dimension Overlap | Overlapping dimension annotations |
| Custom Rules | Company-specific checks (configurable) |

---

## Output Per Drawing

For each drawing checked, the tool generates **8 files**:

### 1. Error Overlay PDF (`_checked.pdf`)
The original drawing with colored error markers overlaid:
- **RED boxes** = HIGH severity (must fix before release)
- **ORANGE boxes** = MEDIUM severity (should fix)
- **BLUE boxes** = LOW severity (recommended improvement)

### 2. Error Report (`_report.txt`)
Detailed text report with:
- Error ID, severity, category
- Human-readable description
- **Actionable fix suggestion** (e.g., "Move dimension 2mm left to centre it")
- Confidence percentage

### 3. Dimensions CSV (`_dimensions.csv`)
Every dimension extracted from the drawing into a spreadsheet:
- Value, tolerance, unit, page number, location
- Ready to open in Excel

### 4. FAI Report (`_FAI_report.csv`)
First Article Inspection report in AS9102 Form 3 format:
- Characteristic number, requirement, tolerance
- Ready for inspector to fill in actual measurements

### 5. Error Heatmap (`_heatmap.pdf`)
Color-coded density map showing where errors concentrate:
- Blue = few errors, Red = many errors

### 6. Compliance Certificate (`_certificate.pdf`)
Formal quality certificate with:
- **PASS** / **CONDITIONAL PASS** / **FAIL** status
- Drawing score (0-100) and letter grade (A-F)
- Error breakdown by category and severity

### 7. Annotation Layer (`_annotations.png`)
Transparent PNG overlay for use in any PDF viewer.

### 8. JSON Results (`_results.json`)
Machine-readable output for integration with other systems.

---

## Smart Features

| Feature | What It Does |
|---|---|
| Drawing Score | 0-100 quality score + letter grade (A-F) per drawing |
| Auto-Fix Suggestions | "Move dimension 2mm left" — not just "error found" |
| Natural Language | Human-readable descriptions engineers understand |
| Confidence % | Each error shows how certain the detection is |
| Error Grouping | Related nearby errors clustered together |
| Standard Detection | Auto-detects ISO / ASME / BS / DIN / JIS |
| Severity Filter | Show only HIGH errors — configurable |
| Duplicate Detection | Warns if same drawing exists under different filenames |
| Heatmap View | Visual hot-spots where errors concentrate |
| Trainable Model | Learns from YOUR company's drawing patterns |

---

## Cost Comparison

| Tool | Annual Cost | Our Tool |
|---|---|---|
| Bluebeam Revu | $240/user/year | $0 |
| InspectionXpert | $3,000/user/year | $0 |
| QualityXpert | $5,000/user/year | $0 |
| SolidWorks Inspection | $4,000/user/year | $0 |
| **10-person team (3 years)** | **$72,000 - $150,000** | **$0** |

---

## ROI Estimate

| Metric | Manual Process | With Tool |
|---|---|---|
| Time per drawing | 30-60 minutes | 1-2 minutes |
| Drawings per day (per person) | 8-15 | 100+ |
| Missed errors | 5-15% | <2% (rule-based) |
| Audit documentation | Manual paperwork | Automatic |
| Quality score tracking | Not done | Automatic per drawing |

**For a team of 5 checking 20 drawings/day:**
- Savings: ~$190,000+/year

---

## Standards Compliance

ISO 128, ISO 129-1, ISO 1101, ISO 2553, ISO 2768, ISO 3098,
ISO 5455, ISO 5457, ISO 6433, ISO 7200, ASME Y14.2, ASME Y14.3,
ASME Y14.5, ASME Y14.34, AS9102, AWS A2.4, BS 8888

---

## Deployment

1. Install Python from python.org
2. Unzip the tool to any folder
3. Double-click `setup.bat`
4. Drop drawings into `Primary_Drawings`
5. Double-click `run.bat`

---

## Summary

- **25+ automated checks** against international standards
- **8 output files per drawing**
- **30 seconds per page** instead of 30 minutes manual review
- **Zero cost** — no subscription, no API keys
- **Trainable** — learns from your drawings
- **Configurable** — add your own rules
- **Audit-ready** — ISO 9001 compliant logging
- **Batch capable** — process 100+ drawings at once
