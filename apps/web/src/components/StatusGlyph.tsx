import type { HealthState } from "@/lib/api/useHealth";

type Kind = HealthState["kind"];

export const STATUS_LABEL: Record<Kind, string> = {
  checking: "Checking",
  online: "Online",
  degraded: "Degraded",
  offline: "Offline",
};

/**
 * Status shape + color. Each state has its own shape, so meaning never rests on
 * color alone; it is always rendered next to a text label.
 */
export function StatusGlyph({ kind, size = 10 }: { kind: Kind; size?: number }) {
  const common = { width: size, height: size, viewBox: "0 0 10 10", "aria-hidden": true } as const;
  switch (kind) {
    case "online":
      return (
        <svg {...common}>
          <circle cx="5" cy="5" r="4.5" fill="var(--color-status-good)" />
        </svg>
      );
    case "degraded":
      return (
        <svg {...common}>
          <path d="M5 0.6 9.6 9.4H0.4Z" fill="var(--color-status-warning)" />
        </svg>
      );
    case "offline":
      return (
        <svg {...common}>
          <rect x="0.8" y="0.8" width="8.4" height="8.4" rx="1" fill="var(--color-status-critical)" />
        </svg>
      );
    case "checking":
      return (
        <svg {...common}>
          <circle cx="5" cy="5" r="3.8" fill="none" stroke="var(--color-text-muted)" strokeWidth="1.4" />
        </svg>
      );
  }
}
