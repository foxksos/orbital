"use client";

import { useState } from "react";
import {
  ENGINES,
  ORBIT_PRESETS,
  SCENARIO_PRESETS,
  type Scenario,
  withPreset,
} from "./scenario";
import styles from "./Transfer.module.css";

type NumericField = Exclude<keyof Scenario, "selected" | "massIs">;

/** A number input that keeps what the user types until it parses. */
function NumberField({
  id,
  label,
  unit,
  value,
  onChange,
  error,
  hint,
}: {
  id: string;
  label: string;
  unit: string;
  value: number;
  onChange: (value: number) => void;
  error?: string;
  hint?: string;
}) {
  const [text, setText] = useState(String(value));
  const [seen, setSeen] = useState(value);
  if (value !== seen) {
    // Follow outside changes (presets), not our own keystrokes.
    setSeen(value);
    if (Number(text) !== value) setText(String(value));
  }
  const invalid = text.trim() === "" || !Number.isFinite(Number(text));
  return (
    <div className={styles.field}>
      <label htmlFor={id}>{label}</label>
      <div className={styles.inputRow}>
        <input
          id={id}
          type="text"
          inputMode="decimal"
          value={text}
          aria-invalid={Boolean(error) || invalid}
          aria-describedby={error ? `${id}-error` : undefined}
          onChange={(event) => {
            setText(event.target.value);
            const parsed = Number(event.target.value);
            if (event.target.value.trim() !== "" && Number.isFinite(parsed)) onChange(parsed);
          }}
        />
        <span className={styles.unit}>{unit}</span>
      </div>
      {hint && !error && <p className={styles.hint}>{hint}</p>}
      {(error || invalid) && (
        <p id={`${id}-error`} className={styles.fieldError} role="alert">
          {error ?? "Enter a number."}
        </p>
      )}
    </div>
  );
}

function OrbitFields({
  title,
  prefix,
  scenario,
  update,
  errors,
}: {
  title: string;
  prefix: "from" | "to";
  scenario: Scenario;
  update: (field: NumericField, value: number) => void;
  errors: Partial<Record<keyof Scenario, string>>;
}) {
  const altitude: NumericField = prefix === "from" ? "fromAltitudeKm" : "toAltitudeKm";
  const inclination: NumericField = prefix === "from" ? "fromInclinationDeg" : "toInclinationDeg";
  return (
    <fieldset className={styles.group}>
      <legend>{title}</legend>
      <div className={styles.presetRow}>
        {ORBIT_PRESETS.map((preset) => (
          <button
            key={preset.label}
            type="button"
            className={styles.chip}
            aria-pressed={Math.abs(scenario[altitude] - preset.altitudeKm) < 1e-6}
            onClick={() => update(altitude, preset.altitudeKm)}
          >
            {preset.label}
          </button>
        ))}
      </div>
      <NumberField
        id={`${prefix}-altitude`}
        label="Altitude"
        unit="km"
        value={scenario[altitude]}
        onChange={(v) => update(altitude, v)}
        error={errors[altitude]}
      />
      <NumberField
        id={`${prefix}-inclination`}
        label="Inclination"
        unit="°"
        value={scenario[inclination]}
        onChange={(v) => update(inclination, v)}
        error={errors[inclination]}
      />
    </fieldset>
  );
}

export function ConfigurePanel({
  scenario,
  onChange,
  errors,
}: {
  scenario: Scenario;
  onChange: (scenario: Scenario) => void;
  errors: Partial<Record<keyof Scenario, string>>;
}) {
  const update = (field: NumericField, value: number) => onChange({ ...scenario, [field]: value });
  return (
    <aside className={styles.configure} aria-label="Transfer scenario">
      <section>
        <h2 className={styles.heading}>Scenario</h2>
        <div className={styles.presetRow}>
          {SCENARIO_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              className={styles.chip}
              onClick={() => onChange(withPreset(scenario, preset.scenario))}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </section>
      <OrbitFields title="From (circular orbit)" prefix="from" scenario={scenario} update={update} errors={errors} />
      <OrbitFields title="To (circular orbit)" prefix="to" scenario={scenario} update={update} errors={errors} />
      <fieldset className={styles.group}>
        <legend>Geometry</legend>
        <NumberField
          id="raan"
          label="Line of nodes (RAAN), shared"
          unit="°"
          value={scenario.raanDeg}
          onChange={(v) => update("raanDeg", v)}
          error={errors.raanDeg}
        />
        <NumberField
          id="rb"
          label="Bi-elliptic r_b, from Earth's center"
          unit="km"
          value={scenario.rbKm}
          onChange={(v) => update("rbKm", v)}
          error={errors.rbKm}
          hint="At least the larger orbit's radius; at most 924,500 km."
        />
      </fieldset>
      <fieldset className={styles.group}>
        <legend>Spacecraft (rocket equation)</legend>
        <NumberField
          id="mass"
          label="Mass"
          unit="kg"
          value={scenario.massKg}
          onChange={(v) => update("massKg", v)}
          error={errors.massKg}
        />
        <div className={styles.field}>
          <label htmlFor="mass-is">The mass is</label>
          {/* In an input row, so it lines up with the fields beside their units. */}
          <div className={styles.inputRow}>
            <select
              id="mass-is"
              className={styles.select}
              value={scenario.massIs}
              onChange={(e) => onChange({ ...scenario, massIs: e.target.value === "start" ? "start" : "final" })}
            >
              <option value="final">after the last burn (delivered)</option>
              <option value="start">before the first burn</option>
            </select>
            <span className={styles.unit} aria-hidden="true" />
          </div>
        </div>
        <NumberField
          id="isp"
          label="Specific impulse"
          unit="s"
          value={scenario.ispS}
          onChange={(v) => update("ispS", v)}
          error={errors.ispS}
        />
        <div className={styles.presetRow} role="group" aria-label="Typical engines">
          {ENGINES.map((engine) => (
            <button
              key={engine.label}
              type="button"
              className={styles.chip}
              aria-pressed={scenario.ispS === engine.ispS}
              onClick={() => update("ispS", engine.ispS)}
            >
              {engine.label} {engine.ispS} s
            </button>
          ))}
        </div>
      </fieldset>
    </aside>
  );
}
