import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { DataSources } from "@/data/DataSources";

export const metadata: Metadata = { title: "Data · ORBITAL" };

export default function DataPage() {
  return (
    <Shell>
      <DataSources />
    </Shell>
  );
}
