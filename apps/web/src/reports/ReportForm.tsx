"use client";

import { type FormEvent, useId, useState } from "react";
import { useDebounced } from "@/lib/useDebounced";
import { EMPTY_SEARCH, type PaperSummary, useLibrarySearch } from "@/library/api";
import { type ReportSpec, useCreateReport } from "./api";
import styles from "./Reports.module.css";

function label(p: PaperSummary): string {
  const who = p.authors[0] ? `${p.authors[0]}${p.authors.length > 1 ? " et al." : ""}` : null;
  return [p.title, who, p.year].filter(Boolean).join(" · ");
}

/** Papers from the library to cite: search, tick, and the ticked ones stay listed. */
function Citations({ cited, onChange }: { cited: PaperSummary[]; onChange: (papers: PaperSummary[]) => void }) {
  const [q, setQ] = useState("");
  const search = useLibrarySearch({ ...EMPTY_SEARCH, q: useDebounced(q, 300) }, 8);
  const found = (search.data?.pages[0]?.papers ?? []).filter((p) => !cited.some((c) => c.id === p.id));
  const row = (p: PaperSummary, on: boolean) => (
    <li key={p.id}>
      <label>
        <input type="checkbox" checked={on} onChange={() => onChange(on ? cited.filter((c) => c.id !== p.id) : [...cited, p])} />
        {label(p)}
      </label>
    </li>
  );
  return (
    <fieldset className={styles.citations}>
      <legend>Cite papers from the library</legend>
      <input type="search" aria-label="Search the library" placeholder="Search the library" value={q} onChange={(e) => setQ(e.target.value)} />
      <ul>
        {cited.map((p) => row(p, true))}
        {found.map((p) => row(p, false))}
      </ul>
      {search.isError && <p role="alert">{search.error.message}</p>}
      {search.data && cited.length + found.length === 0 && <p>{q.trim() ? "No papers match." : "The library is empty."}</p>}
    </fieldset>
  );
}

/** Turn what the page shows into a report: `spec` is asked for when the button is pressed. */
export function ReportForm({ spec, contents }: { spec: () => ReportSpec; contents: string }) {
  const heading = useId();
  const [open, setOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [notes, setNotes] = useState("");
  const [cited, setCited] = useState<PaperSummary[]>([]);
  const create = useCreateReport();

  const submit = (event: FormEvent) => {
    event.preventDefault();
    create.mutate({ ...spec(), title: title.trim() || undefined, notes, papers: cited.map((p) => p.id) });
  };

  return (
    <section aria-labelledby={heading} className={styles.report} data-testid="report">
      <h2 id={heading}>Report</h2>
      <p>
        A zip with {contents}, as Markdown, CSV and figures. It carries the element sets it used, so{" "}
        <code>orbital report check</code> can make it again, byte for byte, long after the catalog has moved on.
      </p>
      {!open ? (
        <button type="button" className={styles.button} onClick={() => setOpen(true)}>
          Create a report
        </button>
      ) : (
        <form onSubmit={submit} aria-label="Report">
          <label>
            Title
            <input value={title} maxLength={200} placeholder="Named after its subject" onChange={(e) => setTitle(e.target.value)} />
          </label>
          <label>
            Notes (Markdown)
            <textarea value={notes} rows={4} maxLength={20_000} onChange={(e) => setNotes(e.target.value)} />
          </label>
          <Citations cited={cited} onChange={setCited} />
          <button type="submit" className={styles.button} disabled={create.isPending}>
            {create.isPending ? "Making the report…" : "Download report"}
          </button>
          {create.isError && <p role="alert">{create.error.message}</p>}
          {create.isSuccess && <p role="status">Downloaded {create.data}.</p>}
        </form>
      )}
    </section>
  );
}
