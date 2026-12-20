"use client";

import { useHealth } from "@/lib/api/useHealth";
import styles from "@/data/Data.module.css";

/** /library: the paper library. Empty until milestone R1 brings imports and search. */
export function LibraryView() {
  const state = useHealth();
  const storage = "health" in state ? state.health.storage : null;
  return (
    <article className={styles.page}>
      <h1 className={styles.title}>Library</h1>
      <p className={styles.lead}>
        Your research papers in one searchable place: PDFs you import, arXiv preprints and NASA technical
        reports, with their metadata and full text.
      </p>

      <h2 className={styles.heading}>Papers</h2>
      <p data-testid="library-empty">The library is empty. Importing and searching papers arrives with milestone R1:</p>
      <ul className={styles.steps}>
        <li>Import PDFs from your computer; their text and metadata are extracted locally.</li>
        <li>Find and import arXiv preprints and NASA technical reports, within each source&apos;s rules.</li>
        <li>Search the full text, filter by year, author, source or tag, and keep notes.</li>
        <li>Export citations as BibTeX.</li>
      </ul>
      <p className={styles.meta}>
        Papers stay on this machine. arXiv allows its PDFs for personal research use only, so ORBITAL never
        serves or shares them; when a paper is shared, it links to the paper&apos;s arXiv page.
      </p>

      <h2 className={styles.heading}>Storage</h2>
      <p data-testid="library-storage">
        {storage === null
          ? "Checking local storage…"
          : storage.ok
            ? `Local storage is ready (database schema version ${storage.schema_version}).`
            : "Local storage is unavailable: check the API's data directory (ORBITAL_DATA_DIR)."}
      </p>
    </article>
  );
}
