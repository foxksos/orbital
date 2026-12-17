import { ApiStatusIndicator } from "@/components/ApiStatusIndicator";
import { SystemsCheck } from "@/components/SystemsCheck";
import styles from "./page.module.css";

export default function Home() {
  return (
    <div className={styles.shell}>
      <header className={styles.topbar}>
        <div className={styles.brand}>
          <span className={styles.wordmark}>ORBITAL</span>
          <span className={styles.tagline}>Mission design environment</span>
        </div>
        <ApiStatusIndicator />
      </header>
      <main className={styles.main}>
        <SystemsCheck />
      </main>
      <footer className={styles.footer}>
        Educational use only. ORBITAL uses idealized models; it is not mission-planning,
        navigation or operations software.
      </footer>
    </div>
  );
}
