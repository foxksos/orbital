import Link from "next/link";
import type { ReactNode } from "react";
import { ApiStatusIndicator } from "./ApiStatusIndicator";
import { NavLinks } from "./NavLinks";
import styles from "./Shell.module.css";

/** Top bar, main area and disclaimer shared by every page. */
export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <Link href="/" className={styles.brand}>
          <span className={styles.wordmark}>ORBITAL</span>
          <span className={styles.tagline}>Aerospace research and analysis</span>
        </Link>
        <NavLinks />
        <Link href="/status" className={styles.statusLink} title="Systems check">
          <ApiStatusIndicator />
        </Link>
      </header>
      <main className={styles.main}>{children}</main>
      <footer className={styles.footer}>
        Educational use only. ORBITAL uses idealized models; it is not mission-planning,
        navigation or operations software.
      </footer>
    </div>
  );
}
