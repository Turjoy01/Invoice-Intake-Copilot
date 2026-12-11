import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { motion } from "framer-motion";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Clock,
  FileCheck2,
  FileStack,
  ShieldAlert,
  Sparkles,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "../../lib/api";
import { formatRelative, formatYen, humanize } from "../../lib/format";
import { qk, useInvoices, useStats } from "../../lib/queries";
import { ATTENTION, STATUS_META } from "../../lib/status";
import { Badge, Button, Card, EmptyState, Skeleton } from "../../components/ui/primitives";

export function DashboardPage() {
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: stats, isLoading: statsLoading } = useStats();
  const { data: invoices = [], isLoading: invLoading } = useInvoices();
  const { data: activity = [] } = useQuery({ queryKey: qk.activity(8), queryFn: () => api.activity(8) });

  const processSamples = useMutation({
    mutationFn: api.processSamples,
    onSuccess: (created) => {
      toast.success(created.length ? `Queued ${created.length} sample invoices` : "All sample invoices are already in the inbox");
      qc.invalidateQueries({ queryKey: qk.invoices });
      qc.invalidateQueries({ queryKey: qk.stats });
      navigate("/invoices");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const registerReady = useMutation({
    mutationFn: api.registerReady,
    onSuccess: (res) => {
      toast.success(`Registered ${res.registered.length} invoice${res.registered.length === 1 ? "" : "s"}`);
      qc.invalidateQueries();
    },
    onError: (err: Error) => toast.error(err.message),
  });

  const by = stats?.by_status ?? {};
  const amt = stats?.amount_by_status ?? {};
  const readyCount = by.ready ?? 0;
  const reviewCount = (by.needs_review ?? 0) + (by.held ?? 0);
  const blockedCount = (by.blocked ?? 0) + (by.duplicate ?? 0) + (by.error ?? 0);
  const registeredCount = by.registered ?? 0;
  const totalCount = stats?.total ?? 0;

  const kpis = [
    { label: "Total ingested", count: totalCount, amount: Object.values(amt).reduce((a, b) => a + (b ?? 0), 0), icon: FileStack, tone: "text-slate-700 bg-slate-100" },
    { label: "Ready to register", count: readyCount, amount: amt.ready ?? 0, icon: FileCheck2, tone: "text-indigo-700 bg-indigo-50" },
    { label: "Needs review", count: reviewCount, amount: (amt.needs_review ?? 0) + (amt.held ?? 0), icon: AlertTriangle, tone: "text-amber-700 bg-amber-50" },
    { label: "Registered", count: registeredCount, amount: amt.registered ?? 0, icon: CheckCircle2, tone: "text-emerald-700 bg-emerald-50" },
    { label: "Blocked / Duplicate", count: blockedCount, amount: (amt.blocked ?? 0) + (amt.duplicate ?? 0) + (amt.error ?? 0), icon: ShieldAlert, tone: "text-rose-700 bg-rose-50" },
  ];

  const attention = invoices.filter((i) => ATTENTION.has(i.status));
  const funnelTotal = Math.max(totalCount, 1);

  if (statsLoading || invLoading) {
    return (
      <div className="mx-auto max-w-[1440px] space-y-6 p-8">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-28" />)}
        </div>
        <Skeleton className="h-64" />
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-[1440px] space-y-6 p-6 lg:p-8">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold tracking-tight text-slate-900">Monthly Invoice Intake</h2>
          <p className="mt-0.5 text-sm text-slate-500">
            AI extracts printed fields, deterministic rules verify every yen, and you approve before posting.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          {totalCount === 0 && (
            <Button variant="primary" onClick={() => processSamples.mutate()} disabled={processSamples.isPending}>
              <Sparkles className="h-4 w-4" />
              Process 12 sample invoices
            </Button>
          )}
          {readyCount > 0 && (
            <Button variant="primary" onClick={() => registerReady.mutate()} disabled={registerReady.isPending}>
              <CheckCircle2 className="h-4 w-4" />
              Register {readyCount} ready
            </Button>
          )}
          <Button variant="secondary" onClick={() => navigate("/invoices")}>
            Open inbox
            <ArrowRight className="h-4 w-4" />
          </Button>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-5">
        {kpis.map((kpi, idx) => {
          const Icon = kpi.icon;
          return (
            <motion.div
              key={kpi.label}
              initial={{ opacity: 0, y: 6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.18, delay: idx * 0.03 }}
            >
              <Card className="p-5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium text-slate-500">{kpi.label}</span>
                  <span className={`flex h-8 w-8 items-center justify-center rounded-lg ${kpi.tone}`}>
                    <Icon className="h-4 w-4" />
                  </span>
                </div>
                <div className="mt-3 flex items-baseline justify-between gap-2">
                  <span className="mono-num text-2xl font-semibold text-slate-900">{kpi.count}</span>
                  <span className="mono-num text-xs font-medium text-slate-500">{formatYen(kpi.amount)}</span>
                </div>
              </Card>
            </motion.div>
          );
        })}
      </div>

      {totalCount > 0 && (
        <Card className="p-5">
          <div className="flex items-center justify-between text-xs font-medium text-slate-600">
            <span>Pipeline breakdown</span>
            <span className="mono-num">{totalCount} invoices</span>
          </div>
          <div className="mt-3 flex h-3 w-full overflow-hidden rounded-full bg-slate-100">
            <div style={{ width: `${(registeredCount / funnelTotal) * 100}%` }} className="bg-emerald-500 transition-all duration-300" title="Registered" />
            <div style={{ width: `${(readyCount / funnelTotal) * 100}%` }} className="bg-indigo-500 transition-all duration-300" title="Ready" />
            <div style={{ width: `${(reviewCount / funnelTotal) * 100}%` }} className="bg-amber-400 transition-all duration-300" title="Needs review / On hold" />
            <div style={{ width: `${(blockedCount / funnelTotal) * 100}%` }} className="bg-rose-500 transition-all duration-300" title="Blocked / Duplicate" />
          </div>
          <div className="mt-3 flex flex-wrap gap-4 text-xs text-slate-500">
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-emerald-500" /> Registered ({registeredCount})</span>
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-indigo-500" /> Ready ({readyCount})</span>
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-amber-400" /> Needs review ({reviewCount})</span>
            <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-rose-500" /> Blocked / Duplicate ({blockedCount})</span>
          </div>
        </Card>
      )}

      {totalCount === 0 ? (
        <EmptyState
          icon={<FileStack className="h-5 w-5" />}
          title="No invoices ingested yet"
          description="Drop PDFs or scanned images in the Inbox, or run the 12 bundled Japanese sample invoices to see the full verification pipeline in action."
          action={
            <Button variant="primary" onClick={() => processSamples.mutate()} disabled={processSamples.isPending}>
              <Sparkles className="h-4 w-4" />
              Process 12 sample invoices
            </Button>
          }
        />
      ) : (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-3">
          <Card className="lg:col-span-2 overflow-hidden">
            <div className="flex items-center justify-between border-b border-[#eef0f4] px-5 py-4">
              <div>
                <h3 className="text-sm font-semibold text-slate-900">Needs your attention</h3>
                <p className="text-xs text-slate-500">Exceptions stopped before touching the accounting API</p>
              </div>
              <Badge tone={attention.length ? "warning" : "success"}>{attention.length} open</Badge>
            </div>
            {attention.length === 0 ? (
              <div className="px-5 py-10 text-center text-sm text-slate-500">
                All exceptions are resolved. Everything remaining is ready or registered.
              </div>
            ) : (
              <div className="divide-y divide-[#eef0f4]">
                {attention.map((inv) => {
                  const meta = STATUS_META[inv.status];
                  return (
                    <Link
                      key={inv.id}
                      to={`/invoices/${inv.id}`}
                      className="flex items-center justify-between gap-4 px-5 py-3.5 hover:bg-slate-50/80 transition-colors"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="truncate text-sm font-medium text-slate-900">
                            {inv.supplier_name ?? inv.filename}
                          </span>
                          <Badge tone={meta.tone} dot>{meta.label}</Badge>
                        </div>
                        <p className="mt-0.5 truncate text-xs text-slate-500">
                          {inv.invoice_number ?? inv.filename} — {inv.reason ?? "Requires review"}
                        </p>
                      </div>
                      <div className="text-right shrink-0">
                        <div className="mono-num text-sm font-medium text-slate-900">{formatYen(inv.total_amount)}</div>
                        <div className="text-[11px] text-indigo-600 font-medium">Review →</div>
                      </div>
                    </Link>
                  );
                })}
              </div>
            )}
          </Card>

          <div className="space-y-6">
            <Card className="p-5">
              <h3 className="text-sm font-semibold text-slate-900">AI extraction cost</h3>
              <p className="mt-0.5 text-xs text-slate-500">Measured from live Gemini token metadata</p>
              <dl className="mt-4 grid grid-cols-2 gap-3 text-sm">
                <div className="rounded-lg bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">Live API calls</dt>
                  <dd className="mono-num mt-1 text-base font-semibold text-slate-900">{stats?.usage.calls ?? 0}</dd>
                </div>
                <div className="rounded-lg bg-slate-50 p-3">
                  <dt className="text-xs text-slate-500">Est. cost (USD)</dt>
                  <dd className="mono-num mt-1 text-base font-semibold text-slate-900">
                    ${(stats?.usage.est_cost_usd ?? 0).toFixed(4)}
                  </dd>
                </div>
              </dl>
              <p className="mt-3 text-xs text-slate-500">
                Typical Gemini 2.5 Flash cost: ~¥0.3–0.5 / invoice (~¥400/month at 1,000 invoices).
              </p>
            </Card>

            <Card className="overflow-hidden">
              <div className="flex items-center justify-between border-b border-[#eef0f4] px-5 py-3.5">
                <h3 className="text-sm font-semibold text-slate-900">Recent activity</h3>
                <Link to="/activity" className="text-xs font-medium text-indigo-600 hover:text-indigo-700">View all</Link>
              </div>
              <div className="divide-y divide-[#eef0f4]">
                {activity.length === 0 ? (
                  <div className="px-5 py-6 text-center text-xs text-slate-500">No events yet.</div>
                ) : (
                  activity.map((item) => (
                    <div key={item.id} className="flex items-start gap-2.5 px-5 py-2.5 text-xs">
                      <Clock className="mt-0.5 h-3.5 w-3.5 shrink-0 text-slate-400" />
                      <div className="min-w-0 flex-1">
                        <span className="font-medium text-slate-800">{humanize(item.action)}</span>
                        <span className="text-slate-500"> · {item.actor}</span>
                      </div>
                      <span className="shrink-0 text-slate-400">{formatRelative(item.at)}</span>
                    </div>
                  ))
                )}
              </div>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
