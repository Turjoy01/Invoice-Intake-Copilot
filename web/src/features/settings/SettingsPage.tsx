import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Cpu, RotateCcw, Server, XCircle } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../lib/api";
import { useHealth, useStats } from "../../lib/queries";
import { Badge, Button, Card, Dialog } from "../../components/ui/primitives";

export function SettingsPage() {
  const [confirmReset, setConfirmReset] = useState(false);
  const qc = useQueryClient();
  const { data: health, refetch } = useHealth();
  const { data: stats } = useStats();

  const resetMut = useMutation({
    mutationFn: api.reset,
    onSuccess: () => {
      setConfirmReset(false);
      toast.success("Workspace and mock accounting API reset");
      qc.invalidateQueries();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  return (
    <div className="mx-auto max-w-4xl space-y-6 p-6 lg:p-8">
      <div>
        <h2 className="text-xl font-semibold tracking-tight text-slate-900">System & Environment</h2>
        <p className="mt-0.5 text-sm text-slate-500">Runtime status of the accounting system integration and AI extraction engine</p>
      </div>

      <Card className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Server className="h-4 w-4 text-slate-500" />
            <h3 className="text-sm font-semibold text-slate-900">Accounting System API</h3>
          </div>
          <Button size="sm" variant="secondary" onClick={() => refetch()}>Test connection</Button>
        </div>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 text-sm">
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="text-xs text-slate-500">Endpoint</div>
            <div className="mono-num mt-1 font-medium text-slate-900">http://localhost:8080</div>
          </div>
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="text-xs text-slate-500">Status</div>
            <div className="mt-1 flex items-center gap-1.5 font-medium">
              {health?.accounting_api ? (
                <><CheckCircle2 className="h-4 w-4 text-emerald-600" /><span className="text-emerald-700">Connected</span></>
              ) : (
                <><XCircle className="h-4 w-4 text-rose-600" /><span className="text-rose-700">Offline</span></>
              )}
            </div>
          </div>
        </div>
      </Card>

      <Card className="p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <Cpu className="h-4 w-4 text-slate-500" />
            <h3 className="text-sm font-semibold text-slate-900">AI Extraction Engine</h3>
          </div>
          <Badge tone={health?.live_ai ? "success" : "info"}>{health?.live_ai ? "Live Gemini" : "Demo Replay Mode"}</Badge>
        </div>
        <p className="text-xs text-slate-600">
          {health?.live_ai
            ? `Running live multimodal extraction via ${health.model}. Responses are cached by file SHA-256 to avoid redundant token spend.`
            : "No GEMINI_API_KEY detected in .env. Bundled sample invoices replay hand-verified recorded extractions; add GEMINI_API_KEY in .env to extract any arbitrary new PDF or scan live."}
        </p>
        <div className="grid grid-cols-3 gap-3 text-sm">
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="text-xs text-slate-500">Live Calls</div>
            <div className="mono-num mt-1 font-semibold text-slate-900">{stats?.usage.calls ?? 0}</div>
          </div>
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="text-xs text-slate-500">Tokens (in / out)</div>
            <div className="mono-num mt-1 font-semibold text-slate-900">
              {(stats?.usage.input_tokens ?? 0).toLocaleString()} / {(stats?.usage.output_tokens ?? 0).toLocaleString()}
            </div>
          </div>
          <div className="rounded-lg bg-slate-50 p-3">
            <div className="text-xs text-slate-500">Est. Cost</div>
            <div className="mono-num mt-1 font-semibold text-slate-900">${(stats?.usage.est_cost_usd ?? 0).toFixed(4)}</div>
          </div>
        </div>
      </Card>

      <Card className="border-rose-200 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h3 className="text-sm font-semibold text-rose-900">Reset demo workspace</h3>
          <p className="mt-0.5 text-xs text-slate-600">Deletes all local invoices, uploads, activity logs, and calls `DELETE /invoices` on the accounting API.</p>
        </div>
        <Button variant="danger" onClick={() => setConfirmReset(true)}>
          <RotateCcw className="h-4 w-4" /> Reset everything
        </Button>
      </Card>

      <Dialog
        open={confirmReset}
        onClose={() => setConfirmReset(false)}
        title="Reset workspace and accounting API?"
        description="This clears all ingested invoices and registered ledger records so you can start a fresh run."
        footer={
          <>
            <Button variant="secondary" onClick={() => setConfirmReset(false)}>Cancel</Button>
            <Button variant="danger" onClick={() => resetMut.mutate()} disabled={resetMut.isPending}>
              {resetMut.isPending ? "Resetting…" : "Confirm Reset"}
            </Button>
          </>
        }
      >
        <p className="text-sm text-slate-600">Your golden fixtures and Gemini response cache remain intact.</p>
      </Dialog>
    </div>
  );
}
