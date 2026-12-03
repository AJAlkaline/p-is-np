"""Reads scaling_data.csv and renders the log-scale family-split figure."""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

FAMILY_STYLE = {
    "tseitin": dict(label="Tseitin (UNSAT, linear-decidable)", color="#0a8a5f", marker="o"),
    "phase": dict(label="Phase-transition 3-SAT (SAT, planted)", color="#2166ac", marker="s"),
    "factor": dict(label="Factoring circuit (SAT)", color="#b26a00", marker="^"),
    "php": dict(label="Pigeonhole (UNSAT, cardinality-decidable)", color="#7b3294", marker="D"),
}


def main():
  df = pd.read_csv("scaling_data.csv")
  df = df[df["vars"].notna()].copy()
  df["vars"] = df["vars"].astype(int)
  df["seconds"] = df["seconds"].astype(float)

  fig, ax = plt.subplots(figsize=(9, 6), dpi=150)

  for fam, style in FAMILY_STYLE.items():
    sub = df[df["family"] == fam]
    if sub.empty:
      continue
    med = sub.groupby("vars")["seconds"].median().sort_index()
    # per-seed scatter
    ax.scatter(
        sub["vars"], sub["seconds"], color=style["color"], alpha=0.35, s=22,
        marker=style["marker"], linewidths=0,
    )
    ax.plot(
        med.index, med.values, color=style["color"], marker=style["marker"],
        markersize=6, linewidth=2, label=style["label"],
    )

  ax.set_yscale("log")
  ax.set_xlabel("number of variables")
  ax.set_ylabel("solve time (seconds, log scale, median over seeds)")
  ax.set_title("jacsat scaling by instance family\n"
               "polynomial where linear structure is recoverable"
               " (GF(2) parity or integer counting),\nexponential where"
               " neither exists")
  ax.grid(True, which="both", alpha=0.25)
  ax.legend(loc="lower right", framealpha=0.9)

  fig.tight_layout()
  fig.savefig("scaling_plot.png")
  print("saved scaling_plot.png")

  # Median table for the reply
  print(
      df.groupby(["family", "vars"])["seconds"]
      .median()
      .round(4)
      .to_string()
  )


if __name__ == "__main__":
  main()
