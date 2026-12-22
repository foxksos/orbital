import Link from "next/link";
import type { ReactNode } from "react";
import { ApiStatusIndicator } from "./ApiStatusIndicator";
import { NavLinks } from "./NavLinks";
import styles from "./Shell.module.css";

/** Top bar, main area and disclaimer shared by every page. */
export function Shell({ children }: { children: ReactNode }) {
  return (
    <div className={styles.shell}>
      <a href="#main" className={styles.skip}>
        Skip to content
      </a>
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
      {/* It scrolls on its own, so the keyboard must be able to reach it. */}
      <main id="main" className={styles.main} tabIndex={0}>{children}</main>
      <footer className={styles.footer}>
        Educational use only. ORBITAL uses idealized models; it is not mission-planning,
        navigation or operations software.
      </footer>
    </div>
  );
}
