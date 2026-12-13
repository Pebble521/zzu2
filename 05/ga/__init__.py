"""Graphical-abstract toolkit (internal package of the graphical-abstract Skill).

Modules
-------
sources   parse materials, resolve quotes to locators, extractive fallback
spec      compact spec -> canonical model, mechanical repairs
chartbind bind a chart spec to the real table cells
render    layered SVG renderers + source-preserving edits
gates     model check, read-back verification, coverage, export compliance
export    PNG/PDF with a recorded backend fallback chain
result    result.json assembly + contract mirroring
pipeline  the one-command orchestrator
"""

__version__ = "3.0.0"
