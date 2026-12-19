"use client";

import { PANEL_ID } from "./AssistantPanel";
import { useAssistant } from "./store";
import styles from "./Assistant.module.css";

/** Opens and closes the assistant panel (top bar). */
export function AssistantToggle() {
  const open = useAssistant((s) => s.open);
  const setOpen = useAssistant((s) => s.setOpen);
  return (
    <button
      type="button"
      className={styles.toggle}
      aria-expanded={open}
      aria-controls={open ? PANEL_ID : undefined}
      onClick={() => setOpen(!open)}
    >
      Assistant
    </button>
  );
}
