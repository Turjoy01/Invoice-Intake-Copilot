import { useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Command } from "cmdk";
import {
  Activity,
  BookOpenCheck,
  Building2,
  CheckCircle2,
  FileSpreadsheet,
  Inbox,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Sparkles,
  Upload,
} from "lucide-react";
import { toast } from "sonner";
import { api } from "../lib/api";
import { cn } from "../lib/cn";
import { formatYen } from "../lib/format";
import { qk, useHealth, useInvoices, useLiveEvents, useStats } from "../lib/queries";
import { ATTENTION, STATUS_META } from "../lib/status";
import { Badge, Button, Kbd } from "../components/ui/primitives";

const NAV = [
  { to: "/", label: "Dashboard", icon: LayoutDashboard, end: true },
  { to: "/invoices", label: "Inbox", icon: Inbox },
  { to: "/ledger", label: "Ledger", icon: BookOpenCheck },
  { to: "/partners", label: "Partners", icon: Building2 },
  { to: "/activity", label: "Activity", icon: Activity },
  { to: "/settings", label: "Settings", icon: Settings },
];

export function Layout() {
  useLiveEvents();
  const [collapsed, setCollapsed] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  const location = useLocation();
  const navigate = useNavigate();
  const qc = useQueryClient();

  const { data: health } = useHealth();
  const { data: stats } = useStats();
  const { data: invoices = [] } = useInvoices();

  const attentionCount = invoices.filter((i) => ATTENTION.has(i.status)).length;
  const firstReview = invoices.find((i) => ATTENTION.has(i.status)) ?? invoices[0];

  const upload = useMutation({
    mutationFn: (files: File[]) => api.upload(files),
    onSuccess: (created) => {
      toast.success(`Uploaded ${created.length} file${created.length === 1 ? "" : "s"} — extracting now`);
      qc.invalidateQueries({ queryKey: qk.invoices });
      qc.invalidateQueries({ queryKey: qk.stats });
      if (location.pathname !== "/invoices") navigate("/invoices");
    },
    onError: (err: Error) => toast.error(err.message),
  });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const breadcrumb = (() => {
    if (location.pathname === "/") return "Dashboard";
    if (location.pathname === "/invoices") return "Invoice Inbox";
    if (location.pathname.startsWith("/invoices/")) return "Review Workspace";
    if (location.pathname === "/ledger") return "Accounting Ledger";
    if (location.pathname === "/partners") return "Partner Master";
    if (location.pathname === "/activity") return "Activity Log";
    if (location.pathname === "/settings") return "Settings";
    return "Invoice Intake";
  })();

  return (
    <div className="flex h-screen w-full overflow-hidden bg-[#f7f8fa]">
      <input
        ref={fileRef}
        type="file"
        multiple
        accept=".pdf,.jpg,.jpeg,.png,.webp,.tif,.tiff"
        className="hidden"
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []);
          if (files.length) upload.mutate(files);
          e.target.value = "";
        }}
      />

      <aside
        className={cn(
          "flex h-full shrink-0 flex-col border-r border-[#e4e7ec] bg-white transition-[width] duration-200",
          collapsed ? "w-[72px]" : "w-[248px]",
        )}
      >
        <div className="flex h-16 items-center justify-between border-b border-[#eef0f4] px-4">
          <Link to="/" className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-xs">
              <FileSpreadsheet className="h-4 w-4" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold tracking-tight text-slate-900">Invoice Copilot</div>
                <div className="truncate text-[11px] text-slate-500">Sample Trading Co.</div>
              </div>
            )}
          </Link>
          <button
            onClick={() => setCollapsed((v) => !v)}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700 cursor-pointer"
            title={collapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {collapsed ? <PanelLeftOpen className="h-4 w-4" /> : <PanelLeftClose className="h-4 w-4" />}
          </button>
        </div>

        <nav className="flex-1 space-y-1 overflow-y-auto p-3">
          {NAV.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.to}
                to={item.to}
                end={item.end}
                className={({ isActive }) =>
                  cn(
                    "group flex items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm font-medium transition-colors",
                    isActive
                      ? "bg-indigo-50 text-indigo-700"
                      : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900",
                  )
                }
              >
                <Icon className="h-4 w-4 shrink-0" />
                {!collapsed && <span className="flex-1 truncate">{item.label}</span>}
                {!collapsed && item.to === "/invoices" && attentionCount > 0 && (
                  <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-800">
                    {attentionCount}
                  </span>
                )}
              </NavLink>
            );
          })}

          {!collapsed && firstReview && (
            <div className="pt-4">
              <div className="px-2.5 pb-1.5 text-[11px] font-medium uppercase tracking-wider text-slate-400">Quick jump</div>
              <Link
                to={`/invoices/${firstReview.id}`}
                className="flex items-center justify-between rounded-lg border border-slate-200 bg-slate-50/70 px-2.5 py-2 text-xs font-medium text-slate-700 hover:border-indigo-200 hover:bg-indigo-50/50 hover:text-indigo-700 transition-colors"
              >
                <span className="truncate">Review next invoice</span>
                <span className="mono-num text-[11px] text-slate-400">{attentionCount || stats?.total || 0}</span>
              </Link>
            </div>
          )}
        </nav>

        <div className="border-t border-[#eef0f4] p-3">
          <div className={cn("flex items-center gap-2.5 rounded-lg bg-slate-50 px-2.5 py-2", collapsed && "justify-center px-0")}>
            <span
              className={cn(
                "h-2 w-2 shrink-0 rounded-full",
                health?.accounting_api ? "bg-emerald-500 shadow-[0_0_0_3px_rgba(16,185,129,0.18)]" : "bg-rose-500",
              )}
            />
            {!collapsed && (
              <div className="min-w-0 flex-1">
                <div className="truncate text-xs font-medium text-slate-800">
                  {health?.accounting_api ? "Accounting API online" : "Accounting API offline"}
                </div>
                <div className="truncate text-[11px] text-slate-500">
                  {health?.live_ai ? `Live · ${health.model}` : "Demo replay mode"}
                </div>
              </div>
            )}
          </div>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <header className="flex h-16 shrink-0 items-center justify-between border-b border-[#e4e7ec] bg-white px-6">
          <div className="flex items-center gap-3 min-w-0">
            <h1 className="truncate text-base font-semibold text-slate-900">{breadcrumb}</h1>
            {health && !health.live_ai && (
              <Badge tone="info" className="hidden sm:inline-flex">
                <Sparkles className="h-3 w-3" />
                Demo mode: recorded sample extractions (set GEMINI_API_KEY for live AI)
              </Badge>
            )}
          </div>

          <div className="flex items-center gap-2.5">
            <button
              onClick={() => setCmdOpen(true)}
              className="flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-slate-50/70 px-3 text-sm text-slate-500 hover:bg-slate-100 hover:text-slate-700 transition-colors cursor-pointer"
            >
              <Search className="h-3.5 w-3.5" />
              <span className="hidden md:inline">Search invoices…</span>
              <Kbd>⌘K</Kbd>
            </button>
            <Button variant="primary" onClick={() => fileRef.current?.click()} disabled={upload.isPending}>
              <Upload className="h-4 w-4" />
              Upload
            </Button>
          </div>
        </header>

        <main className="flex-1 overflow-y-auto">
          <Outlet />
        </main>
      </div>

      {cmdOpen && (
        <div
          className="fixed inset-0 z-50 flex items-start justify-center bg-slate-950/35 pt-24 p-4 backdrop-blur-[2px]"
          onMouseDown={() => setCmdOpen(false)}
        >
          <div
            className="w-full max-w-xl overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl"
            onMouseDown={(e) => e.stopPropagation()}
          >
            <Command className="w-full">
              <div className="flex items-center border-b border-slate-100 px-4">
                <Search className="mr-2.5 h-4 w-4 text-slate-400" />
                <Command.Input
                  autoFocus
                  placeholder="Jump to an invoice, supplier, or page…"
                  className="h-12 w-full bg-transparent text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none"
                />
              </div>
              <Command.List className="max-h-80 overflow-y-auto p-2">
                <Command.Empty className="py-8 text-center text-sm text-slate-500">No matches found.</Command.Empty>
                <Command.Group heading="Pages" className="px-2 py-1 text-[11px] font-medium text-slate-400">
                  {NAV.map((item) => (
                    <Command.Item
                      key={item.to}
                      value={item.label}
                      onSelect={() => {
                        navigate(item.to);
                        setCmdOpen(false);
                      }}
                      className="flex cursor-pointer items-center gap-2.5 rounded-lg px-2.5 py-2 text-sm text-slate-700 aria-selected:bg-indigo-50 aria-selected:text-indigo-700"
                    >
                      <item.icon className="h-4 w-4" />
                      {item.label}
                    </Command.Item>
                  ))}
                </Command.Group>
                {invoices.length > 0 && (
                  <Command.Group heading="Invoices" className="mt-1 px-2 py-1 text-[11px] font-medium text-slate-400">
                    {invoices.map((inv) => (
                      <Command.Item
                        key={inv.id}
                        value={`${inv.filename} ${inv.supplier_name ?? ""} ${inv.invoice_number ?? ""} ${inv.partner_code ?? ""}`}
                        onSelect={() => {
                          navigate(`/invoices/${inv.id}`);
                          setCmdOpen(false);
                        }}
                        className="flex cursor-pointer items-center justify-between gap-3 rounded-lg px-2.5 py-2 text-sm text-slate-700 aria-selected:bg-indigo-50 aria-selected:text-indigo-700"
                      >
                        <div className="min-w-0">
                          <div className="truncate font-medium text-slate-900">
                            {inv.supplier_name ?? inv.filename}
                          </div>
                          <div className="truncate text-xs text-slate-500">
                            {inv.invoice_number ?? inv.filename} · {STATUS_META[inv.status].label}
                          </div>
                        </div>
                        <span className="mono-num shrink-0 text-xs font-medium text-slate-700">
                          {formatYen(inv.total_amount)}
                        </span>
                      </Command.Item>
                    ))}
                  </Command.Group>
                )}
              </Command.List>
              <div className="flex items-center justify-between border-t border-slate-100 bg-slate-50 px-4 py-2 text-[11px] text-slate-500">
                <span className="flex items-center gap-1.5">
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" />
                  Use arrow keys and Enter to navigate
                </span>
                <Kbd>ESC</Kbd>
              </div>
            </Command>
          </div>
        </div>
      )}
    </div>
  );
}
