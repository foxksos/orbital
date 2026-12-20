import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { LibraryView } from "@/library/LibraryView";

export const metadata: Metadata = { title: "Library · ORBITAL" };

export default function LibraryPage() {
  return (
    <Shell>
      <LibraryView />
    </Shell>
  );
}
