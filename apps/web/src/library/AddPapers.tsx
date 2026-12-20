"use client";

import { type FormEvent, useRef, useState } from "react";
import { type ArxivCandidate, type NtrsCandidate, useImport, useSourceSearch } from "./api";
import { authorLine } from "./labels";
import styles from "./Library.module.css";

type Tab = "file" | "arxiv" | "ntrs";

interface Outcome {
  key: string;
  label: string;
  message: string;
  paperId: number | null;
  ok: boolean;
}

function Outcomes({ items, onOpen }: { items: Outcome[]; onOpen: (id: number) => void }) {
  if (items.length === 0) return null;
  return (
    <ul className={styles.outcomes} aria-live="polite" data-testid="import-outcomes">
      {items.map((o) => (
        <li key={o.key} data-ok={o.ok}>
          <strong>{o.label}</strong>: {o.message}
          {o.paperId !== null && (
            <>
              {" "}
              <button type="button" className={styles.link} onClick={() => onOpen(o.paperId!)}>
                Open
              </button>
            </>
          )}
        </li>
      ))}
    </ul>
  );
}

type RecordOutcome = (o: Omit<Outcome, "key">) => void;

function FromFiles({ record }: { record: RecordOutcome }) {
  const importer = useImport();
  const [busy, setBusy] = useState(false);
  const upload = async (files: FileList | null) => {
    if (!files) return;
    setBusy(true);
    for (const file of Array.from(files)) {
      try {
        const result = await importer.mutateAsync({ kind: "pdf", file });
        record({ label: file.name, message: result.message, paperId: result.paper_id, ok: true });
      } catch (error) {
        record({ label: file.name, message: (error as Error).message, paperId: null, ok: false });
      }
    }
    setBusy(false);
  };
  return (
    <div className={styles.tabBody}>
      <label className={styles.fileDrop}>
        <span>Choose PDF files</span>
        <input type="file" accept="application/pdf,.pdf" multiple disabled={busy} onChange={(e) => void upload(e.target.files)} />
      </label>
      <p className={styles.meta}>
        {busy
          ? "Adding…"
          : "Each PDF is copied into ORBITAL's data directory and its text is extracted locally. A PDF already in the library is found, not added twice."}
      </p>
    </div>
  );
}

function SourceSearch({ kind, record }: { kind: "arxiv" | "ntrs"; record: RecordOutcome }) {
  const [draft, setDraft] = useState("");
  const [query, setQuery] = useState("");
  const [withPdf, setWithPdf] = useState(true);
  const search = useSourceSearch(kind, query);
  const importer = useImport();
  const [pending, setPending] = useState<string | null>(null);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    // The same words again (after a refusal or a failure): ask again.
    if (draft.trim() === query) void search.refetch();
    else setQuery(draft.trim());
  };
  const add = async (id: string, title: string) => {
    setPending(id);
    try {
      const result = await importer.mutateAsync({ kind, id, withPdf });
      record({ label: title, message: result.message, paperId: result.paper_id, ok: true });
    } catch (error) {
      record({ label: title, message: (error as Error).message, paperId: null, ok: false });
    }
    setPending(null);
  };
  const name = kind === "arxiv" ? "arXiv" : "NASA NTRS";
  const results: (ArxivCandidate | NtrsCandidate)[] = search.data?.results ?? [];
  return (
    <div className={styles.tabBody}>
      <form className={styles.inline} onSubmit={submit} role="search">
        <input
          type="search"
          aria-label={`Search ${name}`}
          placeholder={kind === "arxiv" ? 'e.g. "bi-elliptic transfer"' : 'e.g. "lunar orbit rendezvous"'}
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          className={styles.searchInput}
        />
        <button type="submit" className={styles.primary} disabled={!draft.trim() || search.isFetching}>
          Search
        </button>
      </form>
      <label className={styles.checkbox}>
        <input type="checkbox" checked={withPdf} onChange={(e) => setWithPdf(e.target.checked)} />
        Download PDFs (without: details{kind === "ntrs" ? ", abstract and NTRS's full text" : " and abstract"} only)
      </label>
      <p className={styles.meta}>
        {kind === "arxiv"
          ? "arXiv allows one request every 3 seconds; a search is cached for a day. Its PDFs are for your own research use and stay on this machine."
          : "Each NASA report keeps its copyright determination. Most are U.S. Government works; journal articles may be copyrighted."}
      </p>
      {search.isFetching && <p className={styles.meta}>Searching {name}…</p>}
      {search.isError && <p role="alert">{search.error.message}</p>}
      {search.data && (
        <>
          <p className={styles.meta}>
            {search.data.total} result{search.data.total === 1 ? "" : "s"} on {name}
            {search.data.total > results.length ? `; showing the best ${results.length}` : ""}
          </p>
          <ul className={styles.candidates} data-testid={`${kind}-results`}>
            {results.map((r) => {
              const id = "arxiv_id" in r ? r.arxiv_id : r.ntrs_id;
              const link = "arxiv_id" in r ? r.abs_url : r.citation_url;
              return (
                <li key={id} className={styles.candidate}>
                  <div>
                    <a href={link} target="_blank" rel="noopener noreferrer" className={styles.resultTitle}>
                      {r.title}
                    </a>
                    <p className={styles.resultMeta}>
                      {authorLine(r.authors)} · {r.year ?? "n.d."} · {id}
                      {"ntrs_id" in r && (r.has_fulltext ? " · full text" : "") + (r.has_pdf ? " · PDF" : "")}
                    </p>
                    {r.abstract && <p className={styles.candidateAbstract}>{r.abstract}</p>}
                  </div>
                  {r.in_library !== null && (r.in_library_has_pdf || !withPdf || ("has_pdf" in r && !r.has_pdf)) ? (
                    <span className={styles.flag}>In library</span>
                  ) : r.in_library !== null ? (
                    <button type="button" className={styles.secondary} disabled={pending !== null} onClick={() => void add(id, r.title)}>
                      {pending === id ? "Adding…" : "Add PDF"}
                    </button>
                  ) : (
                    <button type="button" className={styles.secondary} disabled={pending !== null} onClick={() => void add(id, r.title)}>
                      {pending === id ? "Adding…" : "Add"}
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      )}
    </div>
  );
}

export function AddPapers({ onOpen, onClose }: { onOpen: (id: number) => void; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>("file");
  const [outcomes, setOutcomes] = useState<Outcome[]>([]);
  const sequence = useRef(0);
  const record: RecordOutcome = (o) => {
    sequence.current += 1;
    const key = String(sequence.current);
    setOutcomes((list) => [{ ...o, key }, ...list].slice(0, 20));
  };
  const tabs: [Tab, string][] = [
    ["file", "From this computer"],
    ["arxiv", "arXiv"],
    ["ntrs", "NASA NTRS"],
  ];
  return (
    <section className={styles.addPanel} aria-label="Add papers">
      <div className={styles.tabs} role="tablist">
        {tabs.map(([key, label]) => (
          <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}>
            {label}
          </button>
        ))}
        <button type="button" className={styles.close} onClick={onClose} aria-label="Close adding papers">
          ×
        </button>
      </div>
      {tab === "file" && <FromFiles record={record} />}
      {tab === "arxiv" && <SourceSearch key="arxiv" kind="arxiv" record={record} />}
      {tab === "ntrs" && <SourceSearch key="ntrs" kind="ntrs" record={record} />}
      <Outcomes items={outcomes} onOpen={onOpen} />
    </section>
  );
}
