"""Generate the two README charts from the saved production Athena results."""
import json
from pathlib import Path
import matplotlib.pyplot as plt
from matplotlib.ticker import MaxNLocator

ROOT = Path(__file__).resolve().parents[1]
REPORT = json.loads((ROOT / "results/pharma_snapshots.json").read_text())
OUT = ROOT / "diagrams"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 11, "axes.titleweight": "bold",
    "axes.labelcolor": "#475569", "text.color": "#183955", "axes.edgecolor": "#d7e1e8",
    "xtick.color": "#475569", "ytick.color": "#183955", "svg.fonttype": "none",
})
navy, teal, gray, gold = "#183955", "#087f75", "#95a7b5", "#c48328"


def bars(ax, labels, values, colors, title, max_value, unit=""):
    ax.barh(range(len(labels)), values, color=colors, height=.58, zorder=3)
    ax.set_yticks(range(len(labels)), labels)
    ax.invert_yaxis()
    ax.set_xlim(0, max_value)
    ax.set_title(title, loc="left", pad=14, fontsize=14)
    for i, n in enumerate(values):
        ax.text(n + max_value * .018, i, f"{n:,.0f}{unit}", va="center", fontsize=11, fontweight="bold")
    ax.xaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    ax.grid(axis="x", color="#e5ebef", zorder=0)
    ax.tick_params(axis="both", length=0)
    ax.spines[["top", "right", "left"]].set_visible(False)
    ax.set_axisbelow(True)


status = {r[0]: int(r[1]) for r in REPORT[1]["rows"][1:]}
availability = {r[0]: int(r[1]) for r in REPORT[4]["rows"][1:]}
other_count = sum(availability.values()) - sum(availability[k] for k in ("Available", "Unavailable", "Limited Availability"))

fig = plt.figure(figsize=(11.5, 5.2), facecolor="white")
fig.suptitle("Drug shortage status and package availability", x=.06, ha="left", fontsize=19, fontweight="bold", y=.96)
fig.text(.06,.877,"FDA release · December 11, 2026",fontsize=11,color="#475569")
a = fig.add_axes([.19,.25,.29,.50])
b = fig.add_axes([.68,.25,.28,.50])
bars(a, ["Current", "To be discontinued", "Resolved"], [status["Current"],status["To Be Discontinued"],status["Resolved"]],
     [navy,gray,teal], "All 1,595 presentations", 1320)
bars(b, ["Available","Unavailable","Limited availability","Other descriptions"], [availability["Available"],availability["Unavailable"],availability["Limited Availability"],other_count],
     [teal,navy,gold,gray], "1,112 current presentations", 790)
fig.text(.06,.10,"653 presentations were available despite having a current shortage status.",fontsize=12,weight="bold")
fig.text(.06,.05,"Counts are presentation observations, not distinct drugs. Other descriptions combine seven exact availability labels.",fontsize=10,color="#475569")
fig.savefig(OUT/"shortage-status.svg")
plt.close(fig)

reason = {r[0]: int(r[1]) for r in REPORT[3]["rows"][1:]}
reason_labels = ["Unreported","Other","Increased demand","Active ingredient shortage","Manufacturing discontinuation","Shipping delay","Manufacturing practice rules","Regulatory delay","Inactive ingredient shortage"]
reason_values = [reason[k] for k in ["Unreported","Other","Demand increase for the drug","Shortage of an active ingredient","Discontinuation of the manufacture of the drug","Delay in shipping of the drug","Requirements related to complying with good manufacturing practices","Regulatory delay","Shortage of an inactive ingredient component"]]
manufacturers = [(r[0],float(r[1])) for r in REPORT[2]["rows"][1:] if r[0]!="Unreported"][:5]
fig = plt.figure(figsize=(11.5,7.2),facecolor="white")
fig.suptitle("Manufacturers and reported shortage reasons",x=.06,ha="left",fontsize=19,fontweight="bold",y=.96)
fig.text(.06,.90,"Current shortage presentations only · n = 1,112",fontsize=11,color="#475569")
a=fig.add_axes([.27,.56,.67,.26])
b=fig.add_axes([.27,.12,.67,.35])
bars(a,[r[0] for r in manufacturers],[r[1] for r in manufacturers],[teal]*5,"Manufacturers with the most listed presentations",215)
bars(b,reason_labels,reason_values,[gray,gray]+[navy]*7,"Reasons reported by FDA",790)
fig.text(.06,.032,"Manufacturer counts use fractional attribution, not market share. Unreported reasons: 648 (58.27%).",fontsize=10,color="#475569")
fig.savefig(OUT/"shortage-drivers.svg")
plt.close(fig)
