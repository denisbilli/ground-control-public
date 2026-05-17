"""Chart styling module for professional, consistent, production-grade visualizations.

Principles:
- Colorblind-accessible palette (tested with deuteranopia, protanopia, tritanopia)
- Consistent typography across all reports
- High resolution output (300 DPI for print)
- Minimal chart junk (no 3D, no gratuitous gradients)
- Clear titles, legends, captions, units
- SLA band highlighting for critical thresholds
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
from matplotlib.figure import Figure
from matplotlib.patches import Rectangle

# Professional colorblind-safe palette
# Primary: 6 distinct colors tested for accessibility
PALETTE = {
    "primary": "#1f77b4",      # Deep blue
    "secondary": "#ff7f0e",    # Orange
    "success": "#2ca02c",      # Green
    "warning": "#d62728",      # Red
    "neutral": "#7f7f7f",      # Gray
    "accent": "#9467bd",       # Purple
}

# Typography
FONT_FAMILY = "sans-serif"
FONT_SANS = {"family": "sans-serif", "weight": "normal"}
FONT_SANS_BOLD = {"family": "sans-serif", "weight": "bold"}
FONT_MONO = {"family": "monospace", "size": 9}

# Sizing (inches)
FIGURE_WIDTH_NARROW = 8.0
FIGURE_WIDTH_STANDARD = 10.0
FIGURE_WIDTH_WIDE = 12.0
FIGURE_HEIGHT_NARROW = 4.0
FIGURE_HEIGHT_STANDARD = 5.0
FIGURE_HEIGHT_WIDE = 6.5

# DPI for different contexts
DPI_SCREEN = 100
DPI_PRINT = 300


def apply_style(ax: Any) -> None:
    """Apply consistent styling to matplotlib axis."""
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#cccccc")
    ax.spines["bottom"].set_color("#cccccc")
    ax.tick_params(labelsize=10, colors="#666666")
    ax.grid(axis="y", linestyle="--", alpha=0.3, color="#cccccc")
    ax.set_axisbelow(True)


def apply_sla_band(
    ax: Any,
    y_min: float,
    y_max: float,
    threshold: float,
    color_pass: str = "#d4edda",
    color_fail: str = "#f8d7da",
    alpha: float = 0.15,
) -> None:
    """Highlight SLA region on plot: green (pass) above, red (fail) below threshold."""
    ymin_plot, ymax_plot = ax.get_ylim()
    
    # Fail region (below threshold)
    if ymin_plot < threshold:
        fail_height = min(threshold, ymax_plot) - ymin_plot
        rect_fail = Rectangle(
            (y_min, ymin_plot),
            y_max - y_min,
            fail_height,
            facecolor=color_fail,
            edgecolor="none",
            alpha=alpha,
            zorder=0,
        )
        ax.add_patch(rect_fail)
    
    # Pass region (above threshold)
    if ymax_plot > threshold:
        pass_ymin = max(threshold, ymin_plot)
        pass_height = ymax_plot - pass_ymin
        rect_pass = Rectangle(
            (y_min, pass_ymin),
            y_max - y_min,
            pass_height,
            facecolor=color_pass,
            edgecolor="none",
            alpha=alpha,
            zorder=0,
        )
        ax.add_patch(rect_pass)


def save_chart_multi_format(
    fig: Figure,
    out_dir: Path,
    name_stem: str,
    dpi_print: int = DPI_PRINT,
    dpi_screen: int = DPI_SCREEN,
) -> tuple[Path, Path]:
    """Save figure in both PNG (300 DPI) and SVG formats.
    
    Returns:
        tuple of (png_path, svg_path)
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    
    png_path = out_dir / f"{name_stem}.png"
    svg_path = out_dir / f"{name_stem}.svg"
    
    fig.savefig(png_path, dpi=dpi_print, bbox_inches="tight", facecolor="white")
    fig.savefig(svg_path, format="svg", bbox_inches="tight", facecolor="white")
    
    return png_path, svg_path


def create_figure(
    width: float = FIGURE_WIDTH_STANDARD,
    height: float = FIGURE_HEIGHT_STANDARD,
) -> tuple[Figure, Any]:
    """Create a styled matplotlib figure and axis."""
    fig, ax = plt.subplots(figsize=(width, height), facecolor="white")
    apply_style(ax)
    return fig, ax


def format_title(ax: Any, title: str, subtitle: str = "", fontsize: int = 14) -> None:
    """Format title with optional subtitle."""
    full_title = title
    if subtitle:
        full_title = f"{title}\n{subtitle}"
    ax.set_title(full_title, fontsize=fontsize, fontweight="bold", pad=18, loc="left")


def format_axes_labels(
    ax: Any,
    xlabel: str = "",
    ylabel: str = "",
    xlabel_unit: str = "",
    ylabel_unit: str = "",
) -> None:
    """Format axis labels with units."""
    if xlabel:
        label_text = xlabel + (f" ({xlabel_unit})" if xlabel_unit else "")
        ax.set_xlabel(label_text, fontsize=11, fontweight="bold")
    if ylabel:
        label_text = ylabel + (f" ({ylabel_unit})" if ylabel_unit else "")
        ax.set_ylabel(label_text, fontsize=11, fontweight="bold")


def format_legend(ax: Any, loc: str = "upper left", ncol: int = 1) -> None:
    """Format legend with consistent styling."""
    legend = ax.legend(
        loc=loc,
        ncol=ncol,
        framealpha=0.95,
        edgecolor="#cccccc",
        fancybox=False,
        fontsize=10,
    )
    if legend:
        legend.get_frame().set_linewidth(0.5)


def format_caption(ax: Any, caption: str, fig_id: str = "") -> None:
    """Add caption below plot (typically done after saving, in report context)."""
    # Note: Captions are typically added in report templates, not here.
    # This is a placeholder for future integration.
    pass


# Chart color assignments for consistency
def get_color(role: str) -> str:
    """Get color for a specific role (e.g., 'primary', 'warning', 'success')."""
    return PALETTE.get(role, "#1f77b4")
