import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { LibraryLoader } from "@/library/LibraryLoader";

export const metadata: Metadata = { title: "Library · ORBITAL" };

export default function LibraryPage() {
  return (
    <Shell>
      <LibraryLoader />
    </Shell>
  );
}
