"use client";

import { useEffect } from "react";
import { RATES, type Rate } from "@/sim/clock";
import { useClock, useSimulation } from "@/sim/context";
import { formatElapsed, formatRate, formatUtc } from "@/sim/format";
import styles from "./TimeControls.module.css";

/** Play, rate, scrub and reset for the simulation clock. Space toggles play. */
export function TimeControls({ rates = RATES }: { rates?: readonly Rate[] }) {
  const { clock } = useSimulation();
  const playing = useClock((s) => s.playing);
  const rate = useClock((s) => s.rate);
  const epochMs = useClock((s) => s.epochMs);
  const windowS = useClock((s) => s.windowS);
  // Whole seconds are enough for the readouts; avoids re-rendering on every frame.
  const elapsed = useClock((s) => Math.floor(s.elapsedS));

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      // Space on a control (including SVG chart points with role="button") is the control's.
      const control = "input, select, textarea, button, a, [role='button'], [role='tab'], [role='radio']";
      if (event.code !== "Space" || target?.closest(control)) return;
      event.preventDefault();
      clock.getState().toggle();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [clock]);

  return (
    <div className={styles.bar} role="group" aria-label="Simulation time">
      <button
        type="button"
        className={styles.play}
        aria-pressed={playing}
        aria-label={playing ? "Pause" : "Play"}
        onClick={() => clock.getState().toggle()}
      >
        {playing ? "❚❚" : "▶"}
      </button>
      <div className={styles.rates} role="group" aria-label="Time rate">
        {rates.map((r) => (
          <button
            key={r}
            type="button"
            aria-pressed={rate === r}
            onClick={() => clock.getState().setRate(r)}
          >
            {formatRate(r)}
          </button>
        ))}
      </div>
      <input
        className={styles.scrub}
        type="range"
        min={0}
        max={Math.ceil(windowS)}
        step={1}
        value={elapsed}
        aria-label="Elapsed simulation time"
        aria-valuetext={formatElapsed(elapsed)}
        onChange={(event) => clock.getState().seek(Number(event.target.value))}
      />
      <div className={styles.readout}>
        <span data-testid="sim-utc">{formatUtc(epochMs + elapsed * 1_000)}</span>
        <span data-testid="sim-elapsed" className={styles.elapsed}>
          {formatElapsed(elapsed)}
        </span>
      </div>
      <button
        type="button"
        className={styles.now}
        title="Restart the simulation at the current time"
        onClick={() => clock.getState().reset(Math.floor(Date.now() / 60_000) * 60_000)}
      >
        Now
      </button>
    </div>
  );
}
