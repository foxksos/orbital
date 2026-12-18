import type { Metadata } from "next";
import { ModelCardView } from "@/components/ModelCardView";
import { Shell } from "@/components/Shell";

export const metadata: Metadata = { title: "Model card · ORBITAL" };

export default function ModelPage() {
  return (
    <Shell>
      <ModelCardView />
    </Shell>
  );
}
