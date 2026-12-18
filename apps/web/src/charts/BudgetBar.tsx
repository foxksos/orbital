import styles from "./Charts.module.css";

/**
 * Ordinal steps, light to dark, for burns in time order (validated with the
 * data-viz script: monotone lightness, visible steps, light end ≥ 3:1).
 */
export const BURN_STEPS = ["#d5dde7", "#98a7ba", "#66778d"] as const;

export function burnColor(number: number): string {
  return BURN_STEPS[Math.min(number - 1, BURN_STEPS.length - 1)]!;
}

/**
 * Thin segmented bar: one Δv budget split into burns, beside the list that
 * names them and gives their amounts (so the bar itself carries no text).
 */
export function BudgetBar({ burns }: { burns: { number: number; deltaVMs: number }[] }) {
  const total = burns.reduce((sum, b) => sum + b.deltaVMs, 0);
  return (
    <div
      className={styles.budget}
      role="img"
      aria-label={`Δv budget: ${burns.map((b) => `burn ${b.number} ${b.deltaVMs.toFixed(1)} m/s`).join(", ")}`}
    >
      {burns
        .filter((b) => b.deltaVMs > 0)
        .map((b) => (
          <span
            key={b.number}
            style={{ flexGrow: b.deltaVMs / total, background: burnColor(b.number) }}
          />
        ))}
    </div>
  );
}
