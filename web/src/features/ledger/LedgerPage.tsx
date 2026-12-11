import { AlertTriangle, BookOpenCheck, RefreshCw } from "lucide-react";
import { formatYen } from "../../lib/format";
import { useLedger } from "../../lib/queries";
import { Badge, Button, Card, EmptyState, Skeleton } from "../../components/ui/primitives";

export function LedgerPage() {
  const { data, isLoading, isError, refetch, isFetching } = useLedger();

  return (
    <div className="mx-auto max-w-[1440px] space-y-5 p-6 lg:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">Accounting System Ledger</h2>
          <p className="mt-0.5 text-sm text-slate-500">Live records fetched directly from `GET http://localhost:8080/invoices`</p>
        </div>
        <Button variant="secondary" onClick={() => refetch()} disabled={isFetching}>
          <RefreshCw className={`h-4 w-4 ${isFetching ? "animate-spin" : ""}`} />
          Refresh
        </Button>
      </div>

      {data && data.unmatched_local.length > 0 && (
        <div className="flex items-start gap-3 rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <div className="font-semibold">Reconciliation mismatch detected</div>
            <p className="text-xs text-amber-800 mt-0.5">
              {data.unmatched_local.length} locally registered invoice(s) are not present in the accounting API (likely because the in-memory mock server restarted).
            </p>
          </div>
        </div>
      )}

      {isLoading ? (
        <Skeleton className="h-64" />
      ) : isError ? (
        <EmptyState
          icon={<AlertTriangle className="h-5 w-5 text-rose-500" />}
          title="Accounting API is unreachable"
          description="Make sure accounting_api.py is running on http://localhost:8080."
        />
      ) : !data || data.invoices.length === 0 ? (
        <EmptyState
          icon={<BookOpenCheck className="h-5 w-5" />}
          title="No invoices registered yet"
          description="Once invoices pass verification and are registered from the Inbox or Review Workspace, they appear here."
        />
      ) : (
        <Card className="overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-[#eef0f4] bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                  <th className="py-3 pl-5 pr-3">Accounting ID</th>
                  <th className="px-3 py-3">Partner Code</th>
                  <th className="px-3 py-3">Invoice No.</th>
                  <th className="px-3 py-3">Issue Date</th>
                  <th className="px-3 py-3">Due Date</th>
                  <th className="px-3 py-3 text-right">Lines</th>
                  <th className="px-3 py-3 text-right">Subtotal</th>
                  <th className="px-3 py-3 text-right">Tax</th>
                  <th className="py-3 pl-3 pr-5 text-right">Total (JPY)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#eef0f4]">
                {data.invoices.map((rec) => (
                  <tr key={rec.accounting_id} className="hover:bg-slate-50/70">
                    <td className="py-3 pl-5 pr-3"><Badge tone="success">{rec.accounting_id}</Badge></td>
                    <td className="mono-num px-3 py-3 text-xs font-medium text-slate-700">{rec.partner_code}</td>
                    <td className="mono-num px-3 py-3 text-xs text-slate-800">{rec.invoice_number}</td>
                    <td className="mono-num px-3 py-3 text-xs text-slate-600">{rec.issue_date}</td>
                    <td className="mono-num px-3 py-3 text-xs text-slate-600">{rec.due_date}</td>
                    <td className="mono-num px-3 py-3 text-right text-xs text-slate-600">{rec.line_count}</td>
                    <td className="mono-num px-3 py-3 text-right text-xs text-slate-700">{formatYen(rec.subtotal)}</td>
                    <td className="mono-num px-3 py-3 text-right text-xs text-slate-700">{formatYen(rec.tax_amount)}</td>
                    <td className="mono-num py-3 pl-3 pr-5 text-right font-semibold text-slate-900">{formatYen(rec.total_amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}
