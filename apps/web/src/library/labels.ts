/** Words for the library's codes. */

export const SOURCE_LABEL: Record<string, string> = {
  local: "This computer",
  arxiv: "arXiv",
  ntrs: "NASA NTRS",
};

export function textStatus(status: string, source: string | null | undefined): string {
  switch (status) {
    case "extracted":
      return source === "ntrs_fulltext"
        ? "Full text indexed (NTRS's text, OCR'd for scanned reports)"
        : "Full text indexed (from the PDF)";
    case "no_text_layer":
      return "No text layer (a scan?): searchable by its details only";
    case "failed":
      return "The PDF could not be read: searchable by its details only";
    default:
      return "Details and abstract only";
  }
}

export function authorLine(authors: string[], max = 3): string {
  if (authors.length === 0) return "Unknown authors";
  if (authors.length <= max) return authors.join(", ");
  return `${authors.slice(0, max).join(", ")} et al.`;
}
