"use client";

import { type FormEvent, useState } from "react";
import { type PaperDetail as Paper, paperBibtex, useDeletePaper, usePaper, useUpdatePaper } from "./api";
import { SOURCE_LABEL, textStatus } from "./labels";
import styles from "./Library.module.css";

function formatDate(iso: string): string {
  return new Date(iso).toISOString().slice(0, 10);
}

function EditDetails({ paper, onDone }: { paper: Paper; onDone: () => void }) {
  const update = useUpdatePaper(paper.id);
  const [title, setTitle] = useState(paper.title);
  const [authors, setAuthors] = useState(paper.authors.join("\n"));
  const [year, setYear] = useState(paper.year ? String(paper.year) : "");
  const [doi, setDoi] = useState(paper.doi ?? "");
  const [venue, setVenue] = useState(paper.venue ?? "");
  const submit = (event: FormEvent) => {
    event.preventDefault();
    update.mutate(
      {
        title,
        authors: authors
          .split("\n")
          .map((a) => a.trim())
          .filter(Boolean),
        year: /^\d{4}$/.test(year.trim()) ? Number(year.trim()) : null,
        doi: doi.trim().replace(/^https?:\/\/(dx\.)?doi\.org\//i, "").toLowerCase(),
        venue: venue.trim(),
      },
      { onSuccess: onDone },
    );
  };
  return (
    <form className={styles.editForm} onSubmit={submit} aria-label="Edit details">
      <label>
        Title
        <input value={title} onChange={(e) => setTitle(e.target.value)} required maxLength={500} />
      </label>
      <label>
        Authors, one per line
        <textarea value={authors} onChange={(e) => setAuthors(e.target.value)} rows={3} />
      </label>
      <div className={styles.editRow}>
        <label>
          Year
          <input value={year} onChange={(e) => setYear(e.target.value)} inputMode="numeric" size={6} />
        </label>
        <label>
          DOI
          <input value={doi} onChange={(e) => setDoi(e.target.value)} placeholder="10.xxxx/…" />
        </label>
      </div>
      <label>
        Journal or series
        <input value={venue} onChange={(e) => setVenue(e.target.value)} />
      </label>
      {update.isError && <p role="alert">{update.error.message}</p>}
      <div className={styles.actions}>
        <button type="submit" className={styles.primary} disabled={update.isPending}>
          Save
        </button>
        <button type="button" className={styles.secondary} onClick={onDone}>
          Cancel
        </button>
      </div>
    </form>
  );
}

function Tags({ paper }: { paper: Paper }) {
  const update = useUpdatePaper(paper.id);
  const [draft, setDraft] = useState("");
  const save = (tags: string[]) => update.mutate({ tags });
  const add = (event: FormEvent) => {
    event.preventDefault();
    const tag = draft.trim().toLowerCase();
    if (tag && !paper.tags.includes(tag)) save([...paper.tags, tag]);
    setDraft("");
  };
  return (
    <div>
      <ul className={styles.tagList} aria-label="Tags">
        {paper.tags.map((t) => (
          <li key={t} className={styles.tag}>
            {t}
            <button type="button" aria-label={`Remove tag ${t}`} onClick={() => save(paper.tags.filter((x) => x !== t))}>
              ×
            </button>
          </li>
        ))}
      </ul>
      <form onSubmit={add} className={styles.inline}>
        <input
          aria-label="Add a tag"
          placeholder="Add a tag"
          value={draft}
          maxLength={40}
          onChange={(e) => setDraft(e.target.value)}
        />
        <button type="submit" className={styles.secondary} disabled={!draft.trim()}>
          Add
        </button>
      </form>
      {update.isError && <p role="alert">{update.error.message}</p>}
    </div>
  );
}

function Notes({ paper }: { paper: Paper }) {
  const update = useUpdatePaper(paper.id);
  // Remounted per paper (key), so the draft starts from that paper's notes.
  const [draft, setDraft] = useState(paper.notes);
  const dirty = draft !== paper.notes;
  return (
    <div>
      <textarea
        className={styles.notes}
        aria-label="Notes"
        placeholder="Your notes on this paper (searchable)"
        value={draft}
        maxLength={20_000}
        rows={5}
        onChange={(e) => setDraft(e.target.value)}
      />
      <div className={styles.inline}>
        <button type="button" className={styles.secondary} disabled={!dirty || update.isPending} onClick={() => update.mutate({ notes: draft })}>
          Save notes
        </button>
        <span className={styles.meta} aria-live="polite">
          {update.isPending ? "Saving…" : update.isSuccess && !dirty ? "Saved" : dirty ? "Unsaved changes" : ""}
        </span>
      </div>
      {update.isError && <p role="alert">{update.error.message}</p>}
    </div>
  );
}

export function PaperDetail({ id, onClose }: { id: number; onClose: () => void }) {
  const paper = usePaper(id);
  const remove = useDeletePaper();
  const [editing, setEditing] = useState(false);
  const [copied, setCopied] = useState<string | null>(null);

  if (paper.isError) {
    return (
      <aside className={styles.detail} aria-label="Paper">
        <p role="alert">{paper.error.message}</p>
        <button type="button" className={styles.secondary} onClick={onClose}>
          Close
        </button>
      </aside>
    );
  }
  if (!paper.data) {
    return (
      <aside className={styles.detail} aria-label="Paper">
        <p>Loading…</p>
      </aside>
    );
  }
  const p = paper.data;

  const copyBibtex = async () => {
    try {
      await navigator.clipboard.writeText(await paperBibtex(p.id));
      setCopied("BibTeX copied");
    } catch {
      setCopied("Copying failed; use Export BibTeX instead.");
    }
  };
  const confirmDelete = () => {
    const note = p.source === "local" ? "Its PDF file is deleted too." : "The downloaded file stays in the download log.";
    if (window.confirm(`Remove "${p.title}" from the library? ${note}`)) {
      remove.mutate(p.id, { onSuccess: onClose });
    }
  };

  return (
    <aside className={styles.detail} aria-label="Paper" data-testid="paper-detail">
      <div className={styles.detailHeader}>
        <span className={styles.sourceBadge}>{SOURCE_LABEL[p.source]}</span>
        <button type="button" className={styles.close} onClick={onClose} aria-label="Close the paper">
          ×
        </button>
      </div>
      {editing ? (
        <EditDetails paper={p} onDone={() => setEditing(false)} />
      ) : (
        <>
          <h2 className={styles.detailTitle}>{p.title}</h2>
          <p className={styles.detailAuthors}>{p.authors.join(", ") || "Unknown authors"}</p>
          <dl className={styles.facts}>
            <div>
              <dt>Published</dt>
              <dd>{p.published ?? p.year ?? "Unknown"}</dd>
            </div>
            {p.venue && (
              <div>
                <dt>In</dt>
                <dd>{p.venue}</dd>
              </div>
            )}
            {p.report_number && (
              <div>
                <dt>Report</dt>
                <dd>{p.report_number}</dd>
              </div>
            )}
            <div>
              <dt>Links</dt>
              <dd className={styles.links}>
                {p.source_url && (
                  <a href={p.source_url} target="_blank" rel="noopener noreferrer">
                    {p.source === "ntrs" ? "NTRS record" : p.arxiv_id ? `arXiv:${p.arxiv_id}` : "Source"}
                  </a>
                )}
                {p.doi_url && (
                  <a href={p.doi_url} target="_blank" rel="noopener noreferrer">
                    doi:{p.doi}
                  </a>
                )}
                {!p.source_url && !p.doi_url && "None"}
              </dd>
            </div>
            <div>
              <dt>Text</dt>
              <dd>
                {textStatus(p.text_status, p.text_source)}
                {p.pages ? ` · ${p.pages} pages` : ""}
              </dd>
            </div>
            {p.license && (
              <div>
                <dt>License</dt>
                <dd>{p.license}</dd>
              </div>
            )}
            {p.copyright && (
              <div>
                <dt>Copyright</dt>
                <dd>{p.copyright}</dd>
              </div>
            )}
            <div>
              <dt>Added</dt>
              <dd>{formatDate(p.added_at)}</dd>
            </div>
          </dl>
          <div className={styles.actions}>
            {p.has_pdf && (
              <a className={styles.primary} href={`/api/v1/library/papers/${p.id}/pdf`} target="_blank" rel="noopener noreferrer">
                Open PDF
              </a>
            )}
            <button type="button" className={styles.secondary} onClick={() => setEditing(true)}>
              Edit details
            </button>
            <button type="button" className={styles.secondary} onClick={() => void copyBibtex()}>
              Copy BibTeX
            </button>
          </div>
          {copied && (
            <p className={styles.meta} role="status">
              {copied}
            </p>
          )}
        </>
      )}

      {p.abstract && (
        <section>
          <h3 className={styles.subheading}>Abstract</h3>
          <p className={styles.abstract}>{p.abstract}</p>
        </section>
      )}
      <section>
        <h3 className={styles.subheading}>Tags</h3>
        <Tags paper={p} />
      </section>
      <section>
        <h3 className={styles.subheading}>Notes</h3>
        <Notes key={p.id} paper={p} />
      </section>
      <section className={styles.danger}>
        {remove.isError && <p role="alert">{remove.error.message}</p>}
        <button type="button" className={styles.secondary} onClick={confirmDelete} disabled={remove.isPending}>
          Remove from library
        </button>
      </section>
    </aside>
  );
}
