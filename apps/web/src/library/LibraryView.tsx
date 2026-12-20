"use client";

import { useEffect, useState } from "react";
import { useHealth } from "@/lib/api/useHealth";
import { AddPapers } from "./AddPapers";
import { EMPTY_SEARCH, exportHref, type PaperSummary, type SearchParams, useLibrarySearch, useLibraryStats } from "./api";
import { authorLine, SOURCE_LABEL } from "./labels";
import { PaperDetail } from "./PaperDetail";
import styles from "./Library.module.css";

const PAGE = 25;

/** Words that matched are marked; the rest is plain text (never HTML). */
export function Snippet({ segments }: { segments: { text: string; match: boolean }[] }) {
  if (segments.length === 0) return null;
  return (
    <p className={styles.snippet}>
      {segments.map((s, i) => (s.match ? <mark key={i}>{s.text}</mark> : <span key={i}>{s.text}</span>))}
    </p>
  );
}

function useDebounced<T>(value: T, ms: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setSettled(value), ms);
    return () => window.clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

function ResultItem({ paper, selected, onSelect }: { paper: PaperSummary; selected: boolean; onSelect: () => void }) {
  return (
    <li className={styles.result} data-selected={selected || undefined} data-testid="library-result">
      <button type="button" className={styles.resultButton} onClick={onSelect} aria-pressed={selected}>
        <span className={styles.resultTitle}>{paper.title}</span>
        <span className={styles.resultMeta}>
          {authorLine(paper.authors)} · {paper.year ?? "n.d."} · {SOURCE_LABEL[paper.source]}
          {paper.venue ? ` · ${paper.venue}` : ""}
        </span>
      </button>
      <Snippet segments={paper.snippet} />
      {(paper.tags.length > 0 || paper.text_status !== "extracted") && (
        <p className={styles.badges}>
          {paper.tags.map((t) => (
            <span key={t} className={styles.tag}>
              {t}
            </span>
          ))}
          {paper.text_status === "no_text_layer" && <span className={styles.flag}>No text layer</span>}
          {paper.text_status === "no_text" && <span className={styles.flag}>Abstract only</span>}
          {paper.text_status === "failed" && <span className={styles.flag}>Unreadable PDF</span>}
        </p>
      )}
    </li>
  );
}

/** /library: search the papers, read and annotate one, add more. */
export default function LibraryView() {
  const [params, setParams] = useState<SearchParams>(EMPTY_SEARCH);
  // A link can open a paper: /library?paper=12 (this component runs in the browser only).
  const [selected, setSelected] = useState<number | null>(() => {
    const requested = Number(new URLSearchParams(window.location.search).get("paper"));
    return Number.isInteger(requested) && requested > 0 ? requested : null;
  });
  const [adding, setAdding] = useState(false);
  const settled = useDebounced(params, 250);
  const search = useLibrarySearch(settled, PAGE);
  const found = search.data?.pages.flatMap((page) => page.papers) ?? [];
  const total = search.data?.pages[0]?.total ?? 0;
  const stats = useLibraryStats();
  const health = useHealth();

  useEffect(() => {
    const url = new URL(window.location.href);
    if (selected === null) url.searchParams.delete("paper");
    else url.searchParams.set("paper", String(selected));
    window.history.replaceState(null, "", url);
  }, [selected]);

  const set = <K extends keyof SearchParams>(key: K, value: SearchParams[K]) => {
    setParams((p) => ({ ...p, [key]: value }));
  };

  if (stats.isError) {
    const storage = "health" in health ? health.health.storage : null;
    return (
      <article className={styles.page}>
        <h1 className={styles.title}>Library</h1>
        <p role="alert">
          {storage && !storage.ok
            ? "Local storage is unavailable: check the API's data directory (ORBITAL_DATA_DIR)."
            : "The library needs the ORBITAL API, which is unreachable."}
        </p>
      </article>
    );
  }

  const s = stats.data;
  const empty = s?.total === 0;
  return (
    <div className={styles.layout} data-detail={selected !== null || undefined}>
      <section className={styles.main} aria-label="Library">
        <header className={styles.header}>
          <div>
            <h1 className={styles.title}>Library</h1>
            <p className={styles.meta} data-testid="library-stats">
              {s
                ? `${s.total} paper${s.total === 1 ? "" : "s"}` +
                  Object.entries(s.by_source)
                    .map(([src, n]) => ` · ${n} ${SOURCE_LABEL[src] ?? src}`)
                    .join("")
                : "Loading…"}
            </p>
          </div>
          <div className={styles.actions}>
            <button type="button" className={styles.primary} onClick={() => setAdding((a) => !a)} aria-expanded={adding}>
              Add papers
            </button>
            {s && s.total > 0 && (
              <a className={styles.secondary} href={exportHref(settled)} download="orbital-library.bib">
                Export BibTeX
              </a>
            )}
          </div>
        </header>

        {adding && <AddPapers onOpen={(id) => setSelected(id)} onClose={() => setAdding(false)} />}

        {empty && !adding ? (
          <div className={styles.empty} data-testid="library-empty">
            <p>The library is empty.</p>
            <p className={styles.meta}>
              Add PDFs from this computer, or find papers on arXiv and NASA&apos;s Technical Reports Server.
              Their text is extracted here, and everything stays on this machine.
            </p>
            <button type="button" className={styles.primary} onClick={() => setAdding(true)}>
              Add papers
            </button>
          </div>
        ) : (
          <>
            <form className={styles.searchForm} role="search" onSubmit={(e) => e.preventDefault()}>
              <input
                type="search"
                className={styles.searchInput}
                aria-label="Search the library"
                placeholder='Search titles, authors, abstracts, full text and notes; "exact phrase"'
                value={params.q}
                onChange={(e) => set("q", e.target.value)}
              />
              <div className={styles.filters}>
                <label>
                  Source
                  <select value={params.source} onChange={(e) => set("source", e.target.value as SearchParams["source"])}>
                    <option value="">All</option>
                    <option value="arxiv">arXiv</option>
                    <option value="ntrs">NASA NTRS</option>
                    <option value="local">This computer</option>
                  </select>
                </label>
                <label>
                  Tag
                  <select value={params.tag} onChange={(e) => set("tag", e.target.value)}>
                    <option value="">Any</option>
                    {s?.tags.map((t) => (
                      <option key={t.tag} value={t.tag}>
                        {t.tag} ({t.count})
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  Author
                  <input value={params.author} onChange={(e) => set("author", e.target.value)} size={14} />
                </label>
                <label>
                  From
                  <input
                    inputMode="numeric"
                    placeholder={s?.year_min ? String(s.year_min) : "year"}
                    value={params.yearFrom}
                    onChange={(e) => set("yearFrom", e.target.value)}
                    size={5}
                  />
                </label>
                <label>
                  To
                  <input
                    inputMode="numeric"
                    placeholder={s?.year_max ? String(s.year_max) : "year"}
                    value={params.yearTo}
                    onChange={(e) => set("yearTo", e.target.value)}
                    size={5}
                  />
                </label>
              </div>
            </form>

            {search.isError && <p role="alert">{search.error.message}</p>}
            {search.data && (
              <>
                <p className={styles.meta} aria-live="polite" data-testid="result-count">
                  {total === 0
                    ? "No papers match."
                    : `${total} paper${total === 1 ? "" : "s"}${settled.q ? ", best matches first" : ", newest first"}`}
                </p>
                <ol className={styles.results}>
                  {found.map((p) => (
                    <ResultItem key={p.id} paper={p} selected={p.id === selected} onSelect={() => setSelected(p.id)} />
                  ))}
                </ol>
                {search.hasNextPage && (
                  <button
                    type="button"
                    className={styles.secondary}
                    disabled={search.isFetchingNextPage}
                    onClick={() => void search.fetchNextPage()}
                  >
                    Show more
                  </button>
                )}
              </>
            )}
          </>
        )}
      </section>
      {/* Keyed: an edit form never carries one paper's values over to another. */}
      {selected !== null && <PaperDetail key={selected} id={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
