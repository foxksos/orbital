import { Shell } from "@/components/Shell";
import { WorkbenchLoader } from "@/workbench/WorkbenchLoader";

export default function Home() {
  return (
    <Shell>
      <h1 className="visually-hidden">Satellites in orbit</h1>
      <WorkbenchLoader />
    </Shell>
  );
}
