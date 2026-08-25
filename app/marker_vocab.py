"""Canonical marker vocabulary and alias resolution.

Every blood-test marker stored in lab_markers.marker must be one of the
names in CANONICAL_MARKERS (or a normalised fallback for unknowns).
The model is told to use these names; this module also provides a
deterministic alias map so that existing rows and future model drift
are corrected at insert time.

Add new markers freely -- the vocabulary is intentionally comprehensive
so the model has an unambiguous target for every common panel.
"""
from __future__ import annotations

# ── Canonical vocabulary ───────────────────────────────────────────────
# Each entry: (canonical_name, unit, direction)
# direction: "lower_better", "higher_better", "range", or None
# These are the ONLY names that should appear in lab_markers.marker.

CANONICAL_MARKERS: dict[str, dict] = {
    # ── Lipid Panel ───────────────────────────────────────────────
    "Total Cholesterol":    {"unit": "mg/dL", "direction": "lower_better"},
    "HDL Cholesterol":      {"unit": "mg/dL", "direction": "higher_better"},
    "LDL Cholesterol":      {"unit": "mg/dL", "direction": "lower_better"},
    "Triglycerides":        {"unit": "mg/dL", "direction": "lower_better"},
    "VLDL Cholesterol":     {"unit": "mg/dL", "direction": "lower_better"},
    "Non-HDL Cholesterol":  {"unit": "mg/dL", "direction": "lower_better"},
    "Chol/HDL Ratio":       {"unit": "ratio", "direction": "lower_better"},
    "LDL/HDL Ratio":        {"unit": "ratio", "direction": "lower_better"},
    "ApoB":                 {"unit": "mg/dL", "direction": "lower_better"},
    "Lp(a)":                {"unit": "nmol/L", "direction": "lower_better"},

    # ── CMP (Comprehensive Metabolic Panel) ───────────────────────
    "Glucose":              {"unit": "mg/dL", "direction": "range"},
    "BUN":                  {"unit": "mg/dL", "direction": "range"},
    "Creatinine":           {"unit": "mg/dL", "direction": "range"},
    "BUN/Creatinine Ratio": {"unit": "ratio", "direction": "range"},
    "eGFR":                 {"unit": "mL/min/1.73m2", "direction": "higher_better"},
    "Sodium":               {"unit": "mmol/L", "direction": "range"},
    "Potassium":            {"unit": "mmol/L", "direction": "range"},
    "Chloride":             {"unit": "mmol/L", "direction": "range"},
    "Carbon Dioxide":       {"unit": "mmol/L", "direction": "range"},
    "Calcium":              {"unit": "mg/dL", "direction": "range"},
    "Total Protein":        {"unit": "g/dL", "direction": "range"},
    "Albumin":              {"unit": "g/dL", "direction": "range"},
    "Globulin":             {"unit": "g/dL", "direction": "range"},
    "Albumin/Globulin Ratio": {"unit": "ratio", "direction": "range"},
    "Total Bilirubin":      {"unit": "mg/dL", "direction": "range"},
    "Direct Bilirubin":     {"unit": "mg/dL", "direction": "range"},
    "Alkaline Phosphatase": {"unit": "U/L", "direction": "range"},
    "AST":                  {"unit": "U/L", "direction": "range"},
    "ALT":                  {"unit": "U/L", "direction": "range"},

    # ── CBC (Complete Blood Count) ────────────────────────────────
    "WBC Count":            {"unit": "Thousand/uL", "direction": "range"},
    "RBC Count":            {"unit": "Million/uL", "direction": "range"},
    "Hemoglobin":           {"unit": "g/dL", "direction": "range"},
    "Hematocrit":           {"unit": "%", "direction": "range"},
    "MCV":                  {"unit": "fL", "direction": "range"},
    "MCH":                  {"unit": "pg", "direction": "range"},
    "MCHC":                 {"unit": "g/dL", "direction": "range"},
    "RDW":                  {"unit": "%", "direction": "range"},
    "Platelet Count":       {"unit": "Thousand/uL", "direction": "range"},
    "MPV":                  {"unit": "fL", "direction": "range"},

    # ── CBC Differential (%) ──────────────────────────────────────
    "Neutrophils %":        {"unit": "%", "direction": "range"},
    "Lymphocytes %":        {"unit": "%", "direction": "range"},
    "Monocytes %":          {"unit": "%", "direction": "range"},
    "Eosinophils %":        {"unit": "%", "direction": "range"},
    "Basophils %":          {"unit": "%", "direction": "range"},

    # ── CBC Differential (absolute) ───────────────────────────────
    "Absolute Neutrophils": {"unit": "cells/uL", "direction": "range"},
    "Absolute Lymphocytes": {"unit": "cells/uL", "direction": "range"},
    "Absolute Monocytes":   {"unit": "cells/uL", "direction": "range"},
    "Absolute Eosinophils": {"unit": "cells/uL", "direction": "range"},
    "Absolute Basophils":   {"unit": "cells/uL", "direction": "range"},

    # ── Thyroid ───────────────────────────────────────────────────
    "TSH":                  {"unit": "uIU/mL", "direction": "range"},
    "Free T4":              {"unit": "ng/dL", "direction": "range"},
    "Free T3":              {"unit": "pg/mL", "direction": "range"},
    "Total T4":             {"unit": "ug/dL", "direction": "range"},
    "Total T3":             {"unit": "ng/dL", "direction": "range"},
    "Reverse T3":           {"unit": "ng/dL", "direction": "range"},
    "TPO Antibodies":       {"unit": "IU/mL", "direction": "lower_better"},
    "Thyroglobulin Antibodies": {"unit": "IU/mL", "direction": "lower_better"},

    # ── Diabetes / Metabolic ──────────────────────────────────────
    "HbA1c":                {"unit": "%", "direction": "lower_better"},
    "Insulin":              {"unit": "uIU/mL", "direction": "range"},
    "HOMA-IR":              {"unit": "index", "direction": "lower_better"},
    "C-Peptide":            {"unit": "ng/mL", "direction": "range"},
    "Fructosamine":         {"unit": "umol/L", "direction": "range"},

    # ── Inflammation ──────────────────────────────────────────────
    "hs-CRP":               {"unit": "mg/L", "direction": "lower_better"},
    "CRP":                  {"unit": "mg/L", "direction": "lower_better"},
    "ESR":                  {"unit": "mm/hr", "direction": "lower_better"},
    "Homocysteine":         {"unit": "umol/L", "direction": "lower_better"},
    "Ferritin":             {"unit": "ng/mL", "direction": "range"},

    # ── Iron Panel ────────────────────────────────────────────────
    "Iron":                 {"unit": "ug/dL", "direction": "range"},
    "TIBC":                 {"unit": "ug/dL", "direction": "range"},
    "Iron Saturation":      {"unit": "%", "direction": "range"},

    # ── Hormones ──────────────────────────────────────────────────
    "Testosterone, Total":  {"unit": "ng/dL", "direction": "range"},
    "Testosterone, Free":   {"unit": "pg/mL", "direction": "range"},
    "SHBG":                 {"unit": "nmol/L", "direction": "range"},
    "Estradiol":            {"unit": "pg/mL", "direction": "range"},
    "DHEA-S":               {"unit": "ug/dL", "direction": "range"},
    "Cortisol":             {"unit": "ug/dL", "direction": "range"},
    "Progesterone":         {"unit": "ng/mL", "direction": "range"},
    "LH":                   {"unit": "mIU/mL", "direction": "range"},
    "FSH":                  {"unit": "mIU/mL", "direction": "range"},
    "Prolactin":            {"unit": "ng/mL", "direction": "range"},
    "IGF-1":                {"unit": "ng/mL", "direction": "range"},
    "PSA":                  {"unit": "ng/mL", "direction": "lower_better"},

    # ── Vitamins / Nutrients ──────────────────────────────────────
    "Vitamin D, 25-OH":     {"unit": "ng/mL", "direction": "higher_better"},
    "Vitamin B12":          {"unit": "pg/mL", "direction": "range"},
    "Folate":               {"unit": "ng/mL", "direction": "range"},
    "Magnesium":            {"unit": "mg/dL", "direction": "range"},
    "Phosphorus":           {"unit": "mg/dL", "direction": "range"},
    "Zinc":                 {"unit": "ug/dL", "direction": "range"},

    # ── Liver (extended) ──────────────────────────────────────────
    "GGT":                  {"unit": "U/L", "direction": "range"},
    "LDH":                  {"unit": "U/L", "direction": "range"},

    # ── Kidney (extended) ─────────────────────────────────────────
    "Uric Acid":            {"unit": "mg/dL", "direction": "range"},
    "Cystatin C":           {"unit": "mg/L", "direction": "range"},
    "Microalbumin":         {"unit": "mg/L", "direction": "lower_better"},
    "Microalbumin/Creatinine Ratio": {"unit": "mg/g", "direction": "lower_better"},

    # ── Urinalysis ────────────────────────────────────────────────
    "Urine pH":             {"unit": None, "direction": "range"},
    "Urine Specific Gravity": {"unit": None, "direction": "range"},
    "Urine Protein":        {"unit": None, "direction": None},
    "Urine Glucose":        {"unit": None, "direction": None},
    "Urine Ketones":        {"unit": None, "direction": None},
    "Urine Bilirubin":      {"unit": None, "direction": None},
    "Urine Occult Blood":   {"unit": None, "direction": None},
    "Urine Nitrite":        {"unit": None, "direction": None},
    "Urine Leukocyte Esterase": {"unit": None, "direction": None},
    "Urine WBC":            {"unit": "/HPF", "direction": None},
    "Urine RBC":            {"unit": "/HPF", "direction": None},
    "Urine Bacteria":       {"unit": "/HPF", "direction": None},
    "Urine Color":          {"unit": None, "direction": None},
    "Urine Appearance":     {"unit": None, "direction": None},
    "Hyaline Cast":         {"unit": "/LPF", "direction": None},
    "Squamous Epithelial Cells": {"unit": "/HPF", "direction": None},

    # ── Coagulation ───────────────────────────────────────────────
    "PT":                   {"unit": "seconds", "direction": "range"},
    "INR":                  {"unit": "ratio", "direction": "range"},
    "PTT":                  {"unit": "seconds", "direction": "range"},
    "Fibrinogen":           {"unit": "mg/dL", "direction": "range"},
    "D-Dimer":              {"unit": "ng/mL", "direction": "lower_better"},
}

# Names the model is known to use. Keys are lowercased for matching.
# Every alias maps to a canonical name above.
_ALIAS_MAP_RAW: dict[str, str] = {
    # ── Lipid variants ────────────────────────────────────────────
    "cholesterol total":        "Total Cholesterol",
    "cholesterol, total":       "Total Cholesterol",
    "total cholesterol":        "Total Cholesterol",
    "tc":                       "Total Cholesterol",
    "hdl":                      "HDL Cholesterol",
    "hdl cholesterol":          "HDL Cholesterol",
    "hdl-cholesterol":          "HDL Cholesterol",
    "hdl-c":                    "HDL Cholesterol",
    "ldl":                      "LDL Cholesterol",
    "ldl cholesterol":          "LDL Cholesterol",
    "ldl-cholesterol":          "LDL Cholesterol",
    "ldl (calc)":               "LDL Cholesterol",
    "ldl cholesterol (calc)":   "LDL Cholesterol",
    "ldl-cholesterol (calc)":   "LDL Cholesterol",
    "ldl calculated":           "LDL Cholesterol",
    "ldl (calculated)":         "LDL Cholesterol",
    "ldl-c":                    "LDL Cholesterol",
    "vldl":                     "VLDL Cholesterol",
    "vldl cholesterol":         "VLDL Cholesterol",
    "vldl-cholesterol":         "VLDL Cholesterol",
    "non hdl cholesterol":      "Non-HDL Cholesterol",
    "non-hdl cholesterol":      "Non-HDL Cholesterol",
    "non-hdl":                  "Non-HDL Cholesterol",
    "cholesterol/hdl ratio":    "Chol/HDL Ratio",
    "chol/hdl ratio":           "Chol/HDL Ratio",
    "chol/hdlc ratio":          "Chol/HDL Ratio",
    "tc/hdl ratio":             "Chol/HDL Ratio",
    "total cholesterol/hdl ratio": "Chol/HDL Ratio",
    "ldl/hdl ratio":            "LDL/HDL Ratio",
    "apob":                     "ApoB",
    "apolipoprotein b":         "ApoB",
    "lp(a)":                    "Lp(a)",
    "lipoprotein(a)":           "Lp(a)",
    "lipoprotein (a)":          "Lp(a)",

    # ── CMP variants ─────────────────────────────────────────────
    "blood urea nitrogen":      "BUN",
    "bun":                      "BUN",
    "urea nitrogen":            "BUN",
    "urea nitrogen (bun)":      "BUN",
    "bun/creatinine ratio":     "BUN/Creatinine Ratio",
    "bun/creat ratio":          "BUN/Creatinine Ratio",
    "creatinine":               "Creatinine",
    "egfr":                     "eGFR",
    "gfr":                      "eGFR",
    "est gfr":                  "eGFR",
    "estimated gfr":            "eGFR",
    "egfr non-afr american":    "eGFR",
    "egfr if nonafricn am":     "eGFR",
    "sodium":                   "Sodium",
    "potassium":                "Potassium",
    "chloride":                 "Chloride",
    "carbon dioxide":           "Carbon Dioxide",
    "co2":                      "Carbon Dioxide",
    "bicarbonate":              "Carbon Dioxide",
    "calcium":                  "Calcium",
    "total protein":            "Total Protein",
    "protein, total":           "Total Protein",
    "albumin":                  "Albumin",
    "globulin":                 "Globulin",
    "albumin/globulin ratio":   "Albumin/Globulin Ratio",
    "a/g ratio":                "Albumin/Globulin Ratio",
    "total bilirubin":          "Total Bilirubin",
    "bilirubin, total":         "Total Bilirubin",
    "bilirubin total":          "Total Bilirubin",
    "direct bilirubin":         "Direct Bilirubin",
    "bilirubin, direct":        "Direct Bilirubin",
    "alkaline phosphatase":     "Alkaline Phosphatase",
    "alk phosphatase":          "Alkaline Phosphatase",
    "alk phos":                 "Alkaline Phosphatase",
    "alp":                      "Alkaline Phosphatase",
    "ast":                      "AST",
    "sgot":                     "AST",
    "ast (sgot)":               "AST",
    "alt":                      "ALT",
    "sgpt":                     "ALT",
    "alt (sgpt)":               "ALT",
    "glucose":                  "Glucose",
    "glucose, fasting":         "Glucose",
    "fasting glucose":          "Glucose",

    # ── CBC variants ─────────────────────────────────────────────
    "wbc":                      "WBC Count",
    "wbc count":                "WBC Count",
    "white blood cell count":   "WBC Count",
    "white blood cells":        "WBC Count",
    "rbc":                      "RBC Count",
    "rbc count":                "RBC Count",
    "red blood cell count":     "RBC Count",
    "red blood cells":          "RBC Count",
    "hemoglobin":               "Hemoglobin",
    "hgb":                      "Hemoglobin",
    "hematocrit":               "Hematocrit",
    "hct":                      "Hematocrit",
    "mcv":                      "MCV",
    "mch":                      "MCH",
    "mchc":                     "MCHC",
    "rdw":                      "RDW",
    "rdw-cv":                   "RDW",
    "platelet count":           "Platelet Count",
    "platelets":                "Platelet Count",
    "plt":                      "Platelet Count",
    "mpv":                      "MPV",

    # ── Differential (%) ─────────────────────────────────────────
    "neutrophils":              "Neutrophils %",
    "neutrophils %":            "Neutrophils %",
    "segs":                     "Neutrophils %",
    "lymphocytes":              "Lymphocytes %",
    "lymphocytes %":            "Lymphocytes %",
    "lymphs":                   "Lymphocytes %",
    "monocytes":                "Monocytes %",
    "monocytes %":              "Monocytes %",
    "eosinophils":              "Eosinophils %",
    "eosinophils %":            "Eosinophils %",
    "basophils":                "Basophils %",
    "basophils %":              "Basophils %",

    # ── Differential (absolute) ──────────────────────────────────
    "absolute neutrophils":     "Absolute Neutrophils",
    "neutrophils (absolute)":   "Absolute Neutrophils",
    "abs neutrophils":          "Absolute Neutrophils",
    "anc":                      "Absolute Neutrophils",
    "absolute lymphocytes":     "Absolute Lymphocytes",
    "lymphocytes (absolute)":   "Absolute Lymphocytes",
    "abs lymphocytes":          "Absolute Lymphocytes",
    "absolute monocytes":       "Absolute Monocytes",
    "monocytes (absolute)":     "Absolute Monocytes",
    "abs monocytes":            "Absolute Monocytes",
    "absolute eosinophils":     "Absolute Eosinophils",
    "eosinophils (absolute)":   "Absolute Eosinophils",
    "abs eosinophils":          "Absolute Eosinophils",
    "absolute basophils":       "Absolute Basophils",
    "basophils (absolute)":     "Absolute Basophils",
    "abs basophils":            "Absolute Basophils",

    # ── Thyroid ──────────────────────────────────────────────────
    "tsh":                      "TSH",
    "thyroid stimulating hormone": "TSH",
    "free t4":                  "Free T4",
    "ft4":                      "Free T4",
    "thyroxine, free":          "Free T4",
    "free t3":                  "Free T3",
    "ft3":                      "Free T3",
    "triiodothyronine, free":   "Free T3",
    "total t4":                 "Total T4",
    "t4, total":                "Total T4",
    "total t3":                 "Total T3",
    "t3, total":                "Total T3",
    "reverse t3":               "Reverse T3",
    "rt3":                      "Reverse T3",
    "tpo antibodies":           "TPO Antibodies",
    "thyroid peroxidase ab":    "TPO Antibodies",
    "thyroglobulin antibodies": "Thyroglobulin Antibodies",

    # ── Diabetes / Metabolic ─────────────────────────────────────
    "hba1c":                    "HbA1c",
    "hemoglobin a1c":           "HbA1c",
    "a1c":                      "HbA1c",
    "glycated hemoglobin":      "HbA1c",
    "insulin":                  "Insulin",
    "fasting insulin":          "Insulin",
    "homa-ir":                  "HOMA-IR",
    "c-peptide":                "C-Peptide",

    # ── Inflammation ─────────────────────────────────────────────
    "hs-crp":                   "hs-CRP",
    "hs crp":                   "hs-CRP",
    "high sensitivity crp":     "hs-CRP",
    "c-reactive protein, high sensitivity": "hs-CRP",
    "crp":                      "CRP",
    "c-reactive protein":       "CRP",
    "esr":                      "ESR",
    "sed rate":                 "ESR",
    "homocysteine":             "Homocysteine",
    "ferritin":                 "Ferritin",

    # ── Iron ─────────────────────────────────────────────────────
    "iron":                     "Iron",
    "iron, total":              "Iron",
    "tibc":                     "TIBC",
    "total iron binding capacity": "TIBC",
    "iron saturation":          "Iron Saturation",
    "% saturation":             "Iron Saturation",

    # ── Hormones ─────────────────────────────────────────────────
    "testosterone, total":      "Testosterone, Total",
    "testosterone total":       "Testosterone, Total",
    "total testosterone":       "Testosterone, Total",
    "testosterone, total, ms":  "Testosterone, Total",
    "testosterone, free":       "Testosterone, Free",
    "testosterone free":        "Testosterone, Free",
    "free testosterone":        "Testosterone, Free",
    "shbg":                     "SHBG",
    "sex hormone binding globulin": "SHBG",
    "estradiol":                "Estradiol",
    "e2":                       "Estradiol",
    "dhea-s":                   "DHEA-S",
    "dhea sulfate":             "DHEA-S",
    "cortisol":                 "Cortisol",
    "progesterone":             "Progesterone",
    "lh":                       "LH",
    "luteinizing hormone":      "LH",
    "fsh":                      "FSH",
    "follicle stimulating hormone": "FSH",
    "prolactin":                "Prolactin",
    "igf-1":                    "IGF-1",
    "insulin-like growth factor": "IGF-1",
    "psa":                      "PSA",
    "prostate specific antigen": "PSA",

    # ── Vitamins ─────────────────────────────────────────────────
    "vitamin d":                "Vitamin D, 25-OH",
    "vitamin d, 25-oh":         "Vitamin D, 25-OH",
    "25-hydroxyvitamin d":      "Vitamin D, 25-OH",
    "vitamin b12":              "Vitamin B12",
    "b12":                      "Vitamin B12",
    "folate":                   "Folate",
    "folic acid":               "Folate",
    "magnesium":                "Magnesium",
    "phosphorus":               "Phosphorus",
    "zinc":                     "Zinc",

    # ── Liver (extended) ─────────────────────────────────────────
    "ggt":                      "GGT",
    "gamma-glutamyl transferase": "GGT",
    "ldh":                      "LDH",
    "lactate dehydrogenase":    "LDH",

    # ── Kidney (extended) ────────────────────────────────────────
    "uric acid":                "Uric Acid",
    "cystatin c":               "Cystatin C",

    # ── Urinalysis ───────────────────────────────────────────────
    "urine ph":                 "Urine pH",
    "ph":                       "Urine pH",
    "urine specific gravity":   "Urine Specific Gravity",
    "specific gravity":         "Urine Specific Gravity",
    "sp gravity":               "Urine Specific Gravity",
    "urine protein":            "Urine Protein",
    "urine glucose":            "Urine Glucose",
    "urine ketones":            "Urine Ketones",
    "ketones":                  "Urine Ketones",
    "urine bilirubin":          "Urine Bilirubin",
    "urine occult blood":       "Urine Occult Blood",
    "occult blood":             "Urine Occult Blood",
    "blood":                    "Urine Occult Blood",
    "urine nitrite":            "Urine Nitrite",
    "nitrite":                  "Urine Nitrite",
    "urine leukocyte esterase": "Urine Leukocyte Esterase",
    "leukocyte esterase":       "Urine Leukocyte Esterase",
    "urine wbc":                "Urine WBC",
    "urine rbc":                "Urine RBC",
    "urine bacteria":           "Urine Bacteria",
    "bacteria":                 "Urine Bacteria",
    "urine color":              "Urine Color",
    "color":                    "Urine Color",
    "urine appearance":         "Urine Appearance",
    "appearance":               "Urine Appearance",
    "hyaline cast":             "Hyaline Cast",
    "hyaline casts":            "Hyaline Cast",
    "squamous epithelial cells": "Squamous Epithelial Cells",

    # ── Coagulation ──────────────────────────────────────────────
    "pt":                       "PT",
    "prothrombin time":         "PT",
    "inr":                      "INR",
    "ptt":                      "PTT",
    "aptt":                     "PTT",
    "fibrinogen":               "Fibrinogen",
    "d-dimer":                  "D-Dimer",
}

# Build the lookup: lowercased key -> canonical name.
# Also add every canonical name (lowercased) as its own alias.
ALIAS_MAP: dict[str, str] = {}
for _canon in CANONICAL_MARKERS:
    ALIAS_MAP[_canon.lower()] = _canon
for _alias, _canon in _ALIAS_MAP_RAW.items():
    ALIAS_MAP[_alias.lower()] = _canon


def resolve(marker_name: str) -> str:
    """Resolve a marker name to its canonical form.

    If the name is in the alias map, return the canonical name.
    Otherwise, return a normalised form (title-cased, stripped)
    so unknown markers are at least consistent.
    """
    key = marker_name.strip().lower()
    if key in ALIAS_MAP:
        return ALIAS_MAP[key]
    # Normalise unknown markers to Title Case for consistency.
    return marker_name.strip().title()


def canonical_names_for_prompt() -> str:
    """Return a formatted list of canonical marker names for the AI prompt.

    Grouped by category for clarity. The model should pick from this list.
    """
    lines = []
    lines.append("CANONICAL MARKER NAMES (use these exact names in the 'marker' field):")
    lines.append("")

    groups = {
        "Lipid Panel": [
            "Total Cholesterol", "HDL Cholesterol", "LDL Cholesterol",
            "Triglycerides", "VLDL Cholesterol", "Non-HDL Cholesterol",
            "Chol/HDL Ratio", "LDL/HDL Ratio", "ApoB", "Lp(a)",
        ],
        "CMP": [
            "Glucose", "BUN", "Creatinine", "BUN/Creatinine Ratio", "eGFR",
            "Sodium", "Potassium", "Chloride", "Carbon Dioxide", "Calcium",
            "Total Protein", "Albumin", "Globulin", "Albumin/Globulin Ratio",
            "Total Bilirubin", "Direct Bilirubin",
            "Alkaline Phosphatase", "AST", "ALT",
        ],
        "CBC": [
            "WBC Count", "RBC Count", "Hemoglobin", "Hematocrit",
            "MCV", "MCH", "MCHC", "RDW", "Platelet Count", "MPV",
        ],
        "CBC Differential %": [
            "Neutrophils %", "Lymphocytes %", "Monocytes %",
            "Eosinophils %", "Basophils %",
        ],
        "CBC Differential Absolute": [
            "Absolute Neutrophils", "Absolute Lymphocytes",
            "Absolute Monocytes", "Absolute Eosinophils",
            "Absolute Basophils",
        ],
        "Thyroid": [
            "TSH", "Free T4", "Free T3", "Total T4", "Total T3",
            "Reverse T3", "TPO Antibodies", "Thyroglobulin Antibodies",
        ],
        "Diabetes/Metabolic": [
            "HbA1c", "Insulin", "HOMA-IR", "C-Peptide", "Fructosamine",
        ],
        "Inflammation": [
            "hs-CRP", "CRP", "ESR", "Homocysteine", "Ferritin",
        ],
        "Iron Panel": ["Iron", "TIBC", "Iron Saturation"],
        "Hormones": [
            "Testosterone, Total", "Testosterone, Free", "SHBG",
            "Estradiol", "DHEA-S", "Cortisol", "Progesterone",
            "LH", "FSH", "Prolactin", "IGF-1", "PSA",
        ],
        "Vitamins/Nutrients": [
            "Vitamin D, 25-OH", "Vitamin B12", "Folate",
            "Magnesium", "Phosphorus", "Zinc",
        ],
        "Liver (extended)": ["GGT", "LDH"],
        "Kidney (extended)": ["Uric Acid", "Cystatin C", "Microalbumin",
                              "Microalbumin/Creatinine Ratio"],
        "Urinalysis": [
            "Urine pH", "Urine Specific Gravity", "Urine Protein",
            "Urine Glucose", "Urine Ketones", "Urine Bilirubin",
            "Urine Occult Blood", "Urine Nitrite",
            "Urine Leukocyte Esterase", "Urine WBC", "Urine RBC",
            "Urine Bacteria", "Urine Color", "Urine Appearance",
            "Hyaline Cast", "Squamous Epithelial Cells",
        ],
        "Coagulation": ["PT", "INR", "PTT", "Fibrinogen", "D-Dimer"],
    }

    for group, markers in groups.items():
        lines.append(f"  {group}: {', '.join(markers)}")

    lines.append("")
    lines.append(
        "If a marker is not in this list, use a concise Title Case name. "
        "For urinalysis markers not listed, prefix with 'Urine '."
    )
    return "\n".join(lines)
