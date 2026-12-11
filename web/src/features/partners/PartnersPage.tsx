import { Link } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Building2, Copy, RefreshCw, ShieldAlert } from "lucide-react";
import { toast } from "sonner";
import { api } from "../../lib/api";
import { qk, usePartners } from "../../lib/queries";
import { Badge, Button, Card, Skeleton } from "../../components/ui/primitives";

export function PartnersPage() {
  const qc = useQueryClient();
  const { data, isLoading } = usePartners();

  const refresh = useMutation({
    mutationFn: api.refreshPartners,
    onSuccess: () => {
      toast.success("Partner master refreshed and blocked invoices re-verified");
      qc.invalidateQueries({ queryKey: qk.partners });
      qc.invalidateQueries({ queryKey: qk.invoices });
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const copyRequest = (req: { supplier_name: string | null; registration_number: string | null; address: string | null }) => {
    const text = [
      "Subject: Partner Master Registration Request",
      `Supplier Name: ${req.supplier_name ?? "—"}`,
      `Tax Registration No.: ${req.registration_number ?? "—"}`,
      `Address: ${req.address ?? "—"}`,
    ].join("\n");
    navigator.clipboard.writeText(text);
    toast.success("Partner registration request copied to clipboard");
  };

  if (isLoading) {
    return (
      <div className="mx-auto max-w-[1440px] space-y-5 p-8">
        <Skeleton className="h-44" />
        <Skeleton className="h-64" />
      </div>
    );
  }

  const partners = data?.partners ?? [];
  const requests = data?.requests ?? [];

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 p-6 lg:p-8">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">Supplier Partner Master</h2>
          <p className="mt-0.5 text-sm text-slate-500">Read-only master from the accounting API, plus pending requests for unknown suppliers</p>
        </div>
        <Button variant="secondary" onClick={() => refresh.mutate()} disabled={refresh.isPending}>
          <RefreshCw className={`h-4 w-4 ${refresh.isPending ? "animate-spin" : ""}`} />
          Refresh master & retry blocked
        </Button>
      </div>

      {requests.length > 0 && (
        <Card className="border-rose-200 bg-rose-50/40 overflow-hidden">
          <div className="flex items-center justify-between border-b border-rose-200/70 px-5 py-3.5">
            <div className="flex items-center gap-2 text-sm font-semibold text-rose-900">
              <ShieldAlert className="h-4 w-4 text-rose-600" />
              Partner Registration Requests ({requests.length})
            </div>
            <Badge tone="danger">Blocking registration</Badge>
          </div>
          <div className="divide-y divide-rose-200/60">
            {requests.map((req, i) => (
              <div key={i} className="flex flex-wrap items-center justify-between gap-4 bg-white/80 px-5 py-4">
                <div>
                  <div className="text-sm font-semibold text-slate-900">{req.supplier_name}</div>
                  <div className="mt-0.5 flex flex-wrap gap-3 text-xs text-slate-600">
                    {req.registration_number && <span className="mono-num">Reg: {req.registration_number}</span>}
                    {req.address && <span>{req.address}</span>}
                  </div>
                  <div className="mt-1.5 flex items-center gap-2 text-xs">
                    <span className="text-slate-500">Blocked invoices:</span>
                    {req.invoice_ids.map((id) => (
                      <Link key={id} to={`/invoices/${id}`} className="mono-num font-medium text-indigo-600 hover:underline">
                        {id}
                      </Link>
                    ))}
                  </div>
                </div>
                <Button size="sm" variant="secondary" onClick={() => copyRequest(req)}>
                  <Copy className="h-3.5 w-3.5" /> Copy request
                </Button>
              </div>
            ))}
          </div>
        </Card>
      )}

      <Card className="overflow-hidden">
        <div className="flex items-center gap-2 border-b border-[#eef0f4] px-5 py-3.5 text-sm font-semibold text-slate-900">
          <Building2 className="h-4 w-4 text-slate-500" />
          Registered Partners ({partners.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-[#eef0f4] bg-slate-50/70 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                <th className="py-3 pl-5 pr-3">Code</th>
                <th className="px-3 py-3">Official Name</th>
                <th className="px-3 py-3">Aliases</th>
                <th className="py-3 pl-3 pr-5">Tax Registration No.</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#eef0f4]">
              {partners.map((p) => (
                <tr key={p.partner_code} className="hover:bg-slate-50/70">
                  <td className="mono-num py-3 pl-5 pr-3 font-semibold text-indigo-700">{p.partner_code}</td>
                  <td className="px-3 py-3 font-medium text-slate-900">{p.name}</td>
                  <td className="px-3 py-3">
                    <div className="flex flex-wrap gap-1.5">
                      {p.aliases.map((a) => <Badge key={a} tone="neutral">{a}</Badge>)}
                    </div>
                  </td>
                  <td className="mono-num py-3 pl-3 pr-5 text-xs text-slate-600">{p.registration_no}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}
