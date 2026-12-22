import type { Metadata } from "next";
import { Shell } from "@/components/Shell";
import { TransferLoader } from "@/transfer/TransferLoader";

export const metadata: Metadata = { title: "Transfers · ORBITAL" };

export default function TransferPage() {
  return (
    <Shell>
      <h1 className="visually-hidden">Orbit transfers</h1>
      <TransferLoader />
    </Shell>
  );
}
