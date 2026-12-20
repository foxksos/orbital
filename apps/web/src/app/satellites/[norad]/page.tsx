import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { SatelliteLoader } from "@/analysis/SatelliteLoader";

export const metadata: Metadata = { title: "Satellite · ORBITAL" };

export default async function SatellitePage({ params }: { params: Promise<{ norad: string }> }) {
  const { norad } = await params;
  return (
    <Shell>
      <SatelliteLoader norad={Number(norad)} />
    </Shell>
  );
}
