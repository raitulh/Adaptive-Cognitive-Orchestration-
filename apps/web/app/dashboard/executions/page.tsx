import { Suspense } from "react";
import { ExecutionsManager } from "@/components/dashboard/ExecutionsManager";
export default function ExecutionsPage() {
  return (
    <Suspense fallback={<p className="muted">Loading executions…</p>}>
      <ExecutionsManager />
    </Suspense>
  );
}
