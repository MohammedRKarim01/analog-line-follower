"""Shared matplotlib style for every sim_/calc_ figure (white background, restrained palette)."""
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

BLUE = "#1f4e79"
RED = "#c0504d"
GREEN = "#4f9d69"
GREY = "#7f7f7f"
LIGHT = "#d9d9d9"
TAPE = "#bfbfbf"      # shaded "over tape" band
AMBER = "#b7791f"     # sparing accent (fail region / warnings)

HERE = os.path.dirname(os.path.abspath(__file__))
FIG_DIR = os.path.abspath(os.path.join(HERE, "..", "..", "media", "figures"))


def apply():
    plt.rcParams.update({
        "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
        "font.size": 10, "axes.titlesize": 11, "axes.labelsize": 10, "legend.fontsize": 9,
        "xtick.labelsize": 9, "ytick.labelsize": 9, "axes.titleweight": "bold",
        "axes.titlelocation": "left",
        "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.7,
        "axes.edgecolor": "#8c8c8c", "axes.linewidth": 0.8,
        "axes.spines.top": False, "axes.spines.right": False,
        "lines.linewidth": 1.6, "legend.frameon": False,
        "font.family": "DejaVu Sans", "mathtext.default": "regular",
        "svg.fonttype": "none",
    })


def save(fig, name):
    """Save media/figures/<name>.png (200 dpi) and .svg; returns the PNG path."""
    os.makedirs(FIG_DIR, exist_ok=True)
    png = os.path.join(FIG_DIR, name + ".png")
    fig.savefig(png, dpi=200, bbox_inches="tight")
    fig.savefig(os.path.join(FIG_DIR, name + ".svg"), bbox_inches="tight")
    plt.close(fig)
    return png


def note(ax, text, xy=(0.99, 0.03), ha="right", va="bottom", **kw):
    ax.text(*xy, text, transform=ax.transAxes, ha=ha, va=va, fontsize=8.5, color="#404040", **kw)


apply()
