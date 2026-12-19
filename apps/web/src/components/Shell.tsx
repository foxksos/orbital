import Link from "next/link";
import type { ReactNode } from "react";
import { AssistantPanel } from "@/assistant/AssistantPanel";
import { AssistantToggle } from "@/assistant/AssistantToggle";
import { ApiStatusIndicator } from "./ApiStatusIndicator";
import { NavLinks } from "./NavLinks";
import styles from "./Shell.module.css";

/** Top bar, main area, assistant panel and disclaimer shared by every page. */
export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <Link href="/" className={styles.brand}>
          <span className={styles.wordmark}>ORBITAL</span>
          <span className={styles.tagline}>Mission design environment</span>
        </Link>
        <NavLinks />
        <AssistantToggle />
        <Link href="/status" className={styles.statusLink} title="Systems check">
          <ApiStatusIndicator />
        </Link>
      </header>
      <div className={styles.body}>
        <main className={styles.main}>{children}</main>
        <AssistantPanel />
      </div>
      <footer className={styles.footer}>
        Educational use only. ORBITAL uses idealized models; it is not mission-planning,
        navigation or operations software.
      </footer>
    </div>
  );
}
