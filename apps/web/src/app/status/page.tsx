import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { SystemsCheck } from "@/components/SystemsCheck";
import styles from "./page.module.css";

export const metadata: Metadata = { title: "Systems check · ORBITAL" };

export default function StatusPage() {
  return (
    <Shell>
      <div className={styles.center}>
        <SystemsCheck />
      </div>
    </Shell>
  );
}
