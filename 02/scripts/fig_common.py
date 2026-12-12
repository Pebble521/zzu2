#!/usr/bin/env python3
"""Shared helpers for the data-chart pipeline.

Keeps font setup, style loading, palette selection and provenance id handling
in one place so make_chart.py / chart_check.py / verify_chart.py stay
consistent. Pure standard library + matplotlib (matplotlib is imported lazily
so callers that only need id/colour helpers work without it).

Exit codes: none (library module).
"""
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL_ROOT = HERE.parent
STYLES_PATH = SKILL_ROOT / "assets" / "styles.json"

DEFAULT_PALETTE = [
    "#0072B2",  # blue
    "#D55E00",  # vermillion
    "#009E73",  # bluish green
    "#CC79A7",  # reddish purple
    "#E69F00",  # orange
    "#56B4E9",  # sky blue
    "#F0E442",  # yellow
    "#000000",  # black
]

# Font families that cover CJK; order matters (first found wins).
CJK_FONT_NAMES = [
    "Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Source Han Sans CN",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei", "SimHei",
    "PingFang SC", "Hiragino Sans GB", "Noto Sans CJK JP", "Noto Sans CJK",
    "Arial Unicode MS", "Malgun Gothic",
]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def sanitize_gid(s):
    """Make a stable, XML-id-safe token from arbitrary label fragments.

    Unicode word characters (including CJK) are preserved so distinct Chinese
    series/category labels cannot collapse to the same id; only characters that
    are illegal in an XML Name are replaced with a single underscore.
    """
    s = str(s)
    s = re.sub(r"[^\w\-]+", "_", s, flags=re.UNICODE)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or "x"


def esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def load_styles():
    """Return the named style table from assets/styles.json, or built-in."""
    try:
        data = json.loads(STYLES_PATH.read_text(encoding="utf-8"))
        return data.get("styles", data) if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _deep_merge(base, override):
    out = dict(base)
    for k, v in (override or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def load_style(name_or_path):
    """Resolve a style to a flat config dict.

    Accepts a key into assets/styles.json ("journal", "single_column", ...), a
    JSON/YAML-ish file path, or an already-resolved dict. Built-in defaults are
    always merged underneath so partial specs are safe.
    """
    defaults = {
        "figure_width_in": 7.0,
        "figure_height_in": 4.0,
        "dpi": 300,
        "font_family": "sans-serif",
        "base_font_size": 9,
        "axis_label_size": 9,
        "tick_label_size": 8,
        "legend_size": 8,
        "title_size": 11,
        "line_width": 1.0,
        "marker_size": 4.0,
        "errorbar_capsize": 3,
        "errorbar_linewidth": 0.8,
        "palette": list(DEFAULT_PALETTE),
        "facecolor": "white",
        "grid": False,
        "spine_style": "top_right_off",  # top_right_off | all | none
        "legend_loc": "best",
        "legend_frame": False,
    }
    if isinstance(name_or_path, dict):
        return _deep_merge(defaults, name_or_path)
    if name_or_path is None:
        return dict(defaults)
    name = str(name_or_path)
    # explicit path first
    p = Path(name)
    if p.is_file() and p.suffix.lower() in (".json",):
        try:
            return _deep_merge(defaults, json.loads(p.read_text(encoding="utf-8")))
        except Exception:  # noqa: BLE001
            pass
    styles = load_styles()
    if name in styles:
        return _deep_merge(defaults, styles[name])
    return dict(defaults)


def palette_for(style_cfg):
    pal = style_cfg.get("palette") or DEFAULT_PALETTE
    return list(pal)


def _font_exists(matplotlib_font_manager, name):
    try:
        fl = matplotlib_font_manager.fontManager.ttflist
        names = {f.name for f in fl}
        return name in names
    except Exception:  # noqa: BLE001
        return False


def find_cjk_font():
    """Return the name of an installed CJK-capable font, or None."""
    try:
        import matplotlib.font_manager as fm  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None
    ttflist = fm.fontManager.ttflist
    installed = {f.name for f in ttflist}
    for name in CJK_FONT_NAMES:
        if name in installed:
            return name
    # also accept any font whose name looks CJK-capable as a last resort
    for f in ttflist:
        if any(k in f.name for k in ("CJK", "Han", "Hei", "Song", "Ming",
                                     "YaHei", "PingFang", "Gothic", "Noto Sans SC")):
            return f.name
    return None


def setup_matplotlib(style_cfg=None, prefer_cjk=True):
    """Configure matplotlib rcParams for editable SVG + embedded-font PDF.

    Returns a dict describing the font decision for honest reporting.
    """
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415

    style_cfg = style_cfg or {}
    cjk = find_cjk_font() if prefer_cjk else None

    family = style_cfg.get("font_family", "sans-serif")
    sans_list = []
    if family == "sans-serif":
        if cjk:
            sans_list.append(cjk)
        sans_list += ["DejaVu Sans", "Liberation Sans", "Arial", "Helvetica"]
    else:
        sans_list = [family, "DejaVu Sans"]

    matplotlib.rcParams["svg.fonttype"] = "none"       # text stays <text> (editable)
    matplotlib.rcParams["pdf.fonttype"] = 42            # embed TrueType (selectable)
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["svg.hashsalt"] = "scientific-figure"  # fixed salt -> deterministic ids
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = sans_list
    matplotlib.rcParams["axes.unicode_minus"] = False
    matplotlib.rcParams["text.usetex"] = False
    matplotlib.rcParams["figure.dpi"] = float(style_cfg.get("dpi", 300))
    plt.rcParams.update(matplotlib.rcParams)
    return {
        "cjk_font": cjk,
        "font_family": family,
        "sans_serif_chain": sans_list,
        "svg_fonttype": "none (text kept editable)",
        "pdf_fonttype": 42,
    }


def absolutize_data_paths(spec, base_dir):
    """Rewrite relative data.path entries to be absolute against base_dir.

    Works for a top-level chart spec and recursively for `multi` panels.
    Returns a shallow/deep copy so callers never mutate the caller's dict.
    """
    import copy

    base = Path(base_dir)

    def fix(data):
        if isinstance(data, dict) and data.get("path"):
            p = Path(data["path"])
            if not p.is_absolute():
                data["path"] = str(base / p)

    out = copy.deepcopy(spec)
    if out.get("chart_type") == "multi":
        for panel in out.get("panels") or []:
            if isinstance(panel, dict):
                fix(panel.get("data") or {})
    else:
        fix(out.get("data") or {})
    return out


def raw_of(value):
    """Return the literal source string of a cell, preserving its exact text.

    None stays None; strings are stripped of surrounding whitespace only; all
    other types are rendered with str() so a typed number keeps its source
    literal when the reader returned a string.
    """
    if value is None:
        return None
    if isinstance(value, str):
        return value.strip()
    return str(value)


def numeric(value):
    """Coerce a value to float, returning None for non-numeric/blank."""
    if value is None:
        return None
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).strip()
    if not s or s.lower() in ("na", "n/a", "nan", "null", "none", "—", "-", ""):
        return None
    # strip common thousands separators and unicode minus
    s = s.replace(",", "").replace("\u2212", "-").replace("\u2013", "-")
    try:
        return float(s)
    except ValueError:
        return None
