import { useCallback, useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, Bot, Check,
  CheckCheck, ChevronDown, ChevronRight, CircleAlert, CircleCheck,
  Clock3, FileSearch, History, LayoutDashboard, LoaderCircle, LogOut,
  Mail, Menu, MessageCircle, Plus, RefreshCw, Search, Settings2,
  ShieldCheck, Sparkles, Trash2, Users, X,
} from "lucide-react";

type Role = "operator" | "approver" | "admin";
type User = { id: string; name: string; role: Role; home_tenant: string; entitled_tenants: string[] };
type ApiState<T> = { data: T | null; loading: boolean; error: string; refresh: () => void };
type Screen = "home" | "renewals" | "customers" | "assistant" | "approvals" | "agents" | "settings" | "audit" | "evaluation" | "memory";

const tokenKey = "autarch.session";
const roleLabel: Record<Role, string> = { operator: "Sales workspace", approver: "Approver workspace", admin: "Admin workspace" };

async function api<T = any>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const token = localStorage.getItem(tokenKey) || "";
  const url = `${path}${path.includes("?") ? "&" : "?"}token=${encodeURIComponent(token)}`;
  const response = await fetch(url, {
    method: options.method || "GET",
    headers: { "Content-Type": "application/json" },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (response.status === 401) {
    localStorage.removeItem(tokenKey);
    window.dispatchEvent(new Event("autarch:logout"));
  }
  const result = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(result.detail || `Request failed (${response.status})`);
  return result as T;
}

function useApi<T>(path: string, enabled = true): ApiState<T> {
  const [data, setData] = useState<T | null>(null);
  const [loading, setLoading] = useState(enabled);
  const [error, setError] = useState("");
  const [version, setVersion] = useState(0);
  const refresh = useCallback(() => setVersion(v => v + 1), []);
  useEffect(() => {
    if (!enabled || !path) { setLoading(false); return; }
    let active = true;
    setLoading(true); setError("");
    api<T>(path).then(value => { if (active) setData(value); })
      .catch(e => { if (active) setError(e.message || "Could not load this page."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [path, enabled, version]);
  return { data, loading, error, refresh };
}

function cx(...items: (string | false | null | undefined)[]) { return items.filter(Boolean).join(" "); }
function tenantPath(tenant: string, suffix: string) { return `/api/tenant/${encodeURIComponent(tenant)}/${suffix}`; }
function money(value: number | string) { return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 2 }).format(Number(value || 0)); }
function day(value?: string) { return value ? new Date(`${value.slice(0, 10)}T12:00:00`).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }) : "—"; }
function dateTime(value?: string) { return value ? new Date(value).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" }) : "—"; }

function IconButton({ label, children, onClick, className = "" }: { label: string; children: ReactNode; onClick: () => void; className?: string }) {
  return <button className={cx("icon-button", className)} aria-label={label} title={label} onClick={onClick}>{children}</button>;
}
function Button({ children, onClick, kind = "primary", disabled = false, type = "button", icon }: { children: ReactNode; onClick?: () => void; kind?: "primary" | "secondary" | "quiet" | "danger"; disabled?: boolean; type?: "button" | "submit"; icon?: ReactNode }) {
  return <button type={type} className={`button ${kind}`} onClick={onClick} disabled={disabled}>{icon}{children}</button>;
}
function Badge({ children, tone = "neutral" }: { children: ReactNode; tone?: "neutral" | "green" | "amber" | "red" | "blue" }) {
  return <span className={`badge ${tone}`}><span className="badge-dot" />{children}</span>;
}
function PageHeading({ eyebrow, title, description, actions }: { eyebrow?: string; title: string; description?: string; actions?: ReactNode }) {
  return <div className="page-heading"><div>{eyebrow && <div className="eyebrow">{eyebrow}</div>}<h1>{title}</h1>{description && <p>{description}</p>}</div>{actions && <div className="heading-actions">{actions}</div>}</div>;
}
function Loading({ label = "Loading your workspace" }: { label?: string }) {
  return <div className="state-panel"><LoaderCircle size={21} className="spin"/><span>{label}</span></div>;
}
function ErrorState({ message, retry }: { message: string; retry?: () => void }) {
  return <div className="state-panel error-state"><CircleAlert size={20}/><div><strong>We couldn’t load this information</strong><p>{message}</p>{retry && <Button kind="secondary" onClick={retry} icon={<RefreshCw size={15}/>}>Try again</Button>}</div></div>;
}
function Empty({ title, note, action }: { title: string; note: string; action?: ReactNode }) {
  return <div className="empty-state"><div className="empty-icon"><Sparkles size={20}/></div><strong>{title}</strong><p>{note}</p>{action}</div>;
}
function TableShell({ children, empty }: { children: ReactNode; empty?: boolean }) {
  return empty ? <div className="table-empty">{children}</div> : <div className="table-wrap"><table>{children}</table></div>;
}
function Modal({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  useEffect(() => { const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose(); window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey); }, [onClose]);
  return <div className="modal-scrim" role="presentation" onMouseDown={e => e.target === e.currentTarget && onClose()}><section className="modal" role="dialog" aria-modal="true" aria-label={title}><header><h2>{title}</h2><IconButton label="Close dialog" onClick={onClose}><X size={18}/></IconButton></header>{children}</section></div>;
}

const navByRole: Record<Role, { id: Screen; label: string; icon: typeof LayoutDashboard }[]> = {
  operator: [
    { id: "home", label: "Overview", icon: LayoutDashboard },
    { id: "renewals", label: "Renewals", icon: RefreshCw },
    { id: "customers", label: "Customers", icon: Users },
    { id: "assistant", label: "Ask Autarch", icon: MessageCircle },
  ],
  approver: [
    { id: "home", label: "Overview", icon: LayoutDashboard },
    { id: "approvals", label: "Approvals", icon: CheckCheck },
    { id: "renewals", label: "Renewals", icon: RefreshCw },
    { id: "customers", label: "Customers", icon: Users },
  ],
  admin: [
    { id: "home", label: "Overview", icon: LayoutDashboard },
    { id: "agents", label: "Agents", icon: Bot },
    { id: "approvals", label: "Approvals", icon: CheckCheck },
    { id: "settings", label: "Workspace settings", icon: Settings2 },
    { id: "audit", label: "Audit & activity", icon: Activity },
    { id: "evaluation", label: "Evaluations", icon: FileSearch },
    { id: "memory", label: "Agent memory", icon: Sparkles },
  ],
};

export function App() {
  const [user, setUser] = useState<User | null>(null);
  const [booting, setBooting] = useState(Boolean(localStorage.getItem(tokenKey)));
  const [screen, setScreen] = useState<Screen>((location.hash.slice(1) as Screen) || "home");
  const [tenant, setTenant] = useState("");
  const [tenants, setTenants] = useState<any[]>([]);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [toast, setToast] = useState("");
  const [approvalCount, setApprovalCount] = useState(0);

  const notify = useCallback((message: string) => { setToast(message); window.setTimeout(() => setToast(""), 3600); }, []);
  const logout = useCallback(() => { localStorage.removeItem(tokenKey); setUser(null); setTenant(""); }, []);
  useEffect(() => {
    const onLogout = () => { setUser(null); setBooting(false); };
    window.addEventListener("autarch:logout", onLogout);
    return () => window.removeEventListener("autarch:logout", onLogout);
  }, []);
  useEffect(() => {
    const t = localStorage.getItem(tokenKey);
    if (!t) { setBooting(false); return; }
    api<User>("/api/me").then(me => { setUser(me); setTenant(me.home_tenant); })
      .catch(() => setUser(null)).finally(() => setBooting(false));
  }, []);
  useEffect(() => {
    if (!user) return;
    const sync = () => { const next = location.hash.slice(1) as Screen; if (next) setScreen(next); };
    window.addEventListener("hashchange", sync); return () => window.removeEventListener("hashchange", sync);
  }, [user]);
  useEffect(() => {
    if (user?.role !== "admin") return;
    api<any[]>("/api/tenants").then(setTenants).catch(() => setTenants([]));
  }, [user]);
  useEffect(() => {
    if (!user || user.role === "operator" || !tenant) { setApprovalCount(0); return; }
    api<any[]>(tenantPath(tenant, "approvals")).then(rows => setApprovalCount(rows.filter(r => r.status === "pending").length)).catch(() => setApprovalCount(0));
  }, [tenant, user, screen]);

  async function login(name: string, password: string) {
    try {
      const result = await api<{ token: string; user: User }>("/api/login", { method: "POST", body: { user: name, password } });
      localStorage.setItem(tokenKey, result.token);
      const me = await api<User>("/api/me"); setUser(me); setTenant(me.home_tenant); setScreen("home"); location.hash = "home";
    } catch (error: any) { notify(error.message || "Sign in failed"); }
  }

  const go = useCallback((next: Screen) => { setScreen(next); setMobileOpen(false); location.hash = next; }, []);
  const nav = user ? navByRole[user.role] : [];
  const visibleScreen = nav.some(n => n.id === screen) || (user?.role === "admin" && ["renewals", "customers", "assistant"].includes(screen));

  if (booting) return <Loading label="Opening your workspace"/>;
  if (!user) return <Login onLogin={login} toast={toast}/>;
  if (!visibleScreen) { queueMicrotask(() => go("home")); }

  const sharedProps = { tenant, user, go, notify };
  return <div className="app-shell">
    <div className={cx("mobile-scrim", mobileOpen && "open")} onClick={() => setMobileOpen(false)} />
    <aside className={cx("sidebar", mobileOpen && "sidebar-open")}>
      <div className="brand"><div className="brand-mark"><ShieldCheck size={19}/></div><div><strong>autarch</strong><span>Renewals, under control</span></div><IconButton label="Close navigation" className="mobile-close" onClick={() => setMobileOpen(false)}><X size={18}/></IconButton></div>
      <div className="workspace-kicker">{roleLabel[user.role]}</div>
      <nav className="side-nav" aria-label="Main navigation">
        {nav.map(item => { const Icon = item.icon; return <button key={item.id} onClick={() => go(item.id)} className={cx("nav-item", screen === item.id && "active")}><Icon size={18}/><span>{item.label}</span>{item.id === "approvals" && approvalCount > 0 && <span className="nav-count">{approvalCount}</span>}</button>; })}
        {user.role === "admin" && <div className="nav-divider"/>}
        {user.role === "admin" && <button onClick={() => go("renewals")} className={cx("nav-item", screen === "renewals" && "active")}><RefreshCw size={18}/><span>Renewals</span></button>}
        {user.role === "admin" && <button onClick={() => go("customers")} className={cx("nav-item", screen === "customers" && "active")}><Users size={18}/><span>Customers</span></button>}
        {user.role === "admin" && <button onClick={() => go("assistant")} className={cx("nav-item", screen === "assistant" && "active")}><MessageCircle size={18}/><span>Ask Autarch</span></button>}
      </nav>
      <div className="sidebar-bottom"><div className="demo-label"><span className="demo-dot"/>Demo workspace</div><div className="profile-row"><div className="avatar">{user.name.split(" ").map(n => n[0]).slice(0, 2).join("")}</div><div className="profile-text"><strong>{user.name}</strong><span>{tenant}</span></div><IconButton label="Sign out" onClick={logout}><LogOut size={17}/></IconButton></div></div>
    </aside>
    <div className="main-column">
      <header className="topbar"><div className="topbar-left"><IconButton label="Open navigation" className="mobile-menu" onClick={() => setMobileOpen(true)}><Menu size={20}/></IconButton><div className="breadcrumb">Workspace <ChevronRight size={14}/><strong>{nav.find(n => n.id === screen)?.label || ({ renewals: "Renewals", customers: "Customers", assistant: "Ask Autarch" } as any)[screen] || "Overview"}</strong></div></div>
        <div className="topbar-right">{user.role === "admin" && tenants.length > 0 && <label className="tenant-picker"><span>Workspace</span><select aria-label="Select tenant" value={tenant} onChange={e => setTenant(e.target.value)}>{tenants.map(t => <option key={t.id} value={t.id}>{t.name}</option>)}</select><ChevronDown size={14}/></label>}<span className="topbar-divider"/><div className="user-role"><span className="presence-dot"/>{user.role === "admin" ? "Administrator" : user.role === "approver" ? "Approver" : "Operator"}</div></div>
      </header>
      <main className="content" key={`${screen}-${tenant}`}>
        {screen === "home" && <Home {...sharedProps}/>}
        {screen === "renewals" && <Renewals {...sharedProps}/>}
        {screen === "customers" && <Customers {...sharedProps}/>}
        {screen === "assistant" && <Assistant {...sharedProps}/>}
        {screen === "approvals" && <Approvals {...sharedProps}/>}
        {screen === "agents" && user.role === "admin" && <Agents {...sharedProps}/>}
        {screen === "settings" && user.role === "admin" && <Settings {...sharedProps}/>}
        {screen === "audit" && user.role === "admin" && <Audit {...sharedProps}/>}
        {screen === "evaluation" && user.role === "admin" && <Evaluation {...sharedProps}/>}
        {screen === "memory" && user.role === "admin" && <Memory {...sharedProps}/>}
      </main>
      <footer className="footer"><span>Autarch helps teams prepare customer renewals with review built in.</span><span className="footer-demo"><span className="demo-dot"/> Synthetic CRM · Mock email</span></footer>
    </div>
    {toast && <div className="toast" role="status"><CircleCheck size={17}/>{toast}</div>}
  </div>;
}

function Login({ onLogin, toast }: { onLogin: (u: string, p: string) => void; toast: string }) {
  const [name, setName] = useState(""); const [password, setPassword] = useState("");
  const submit = (e: FormEvent) => { e.preventDefault(); onLogin(name.trim(), password); };
  const demo = (u: string, p: string) => { setName(u); setPassword(p); onLogin(u, p); };
  return <div className="login-page"><div className="login-visual"><div className="login-brand"><div className="brand-mark"><ShieldCheck size={19}/></div><strong>autarch</strong></div><div className="login-story"><div className="eyebrow light">Customer renewals, under control</div><h1>Keep every renewal moving—with the right review at every step.</h1><p>Spot upcoming renewals, prepare consistent offers, and give your team a clear path to approve customer follow-ups.</p><div className="login-proof"><span><Check size={15}/> Offers follow your rules</span><span><Check size={15}/> Sends wait for approval</span><span><Check size={15}/> Every action has a record</span></div></div><div className="login-bottom">A guided demonstration using synthetic customer data.</div></div>
    <div className="login-form-wrap"><form className="login-card" onSubmit={submit}><div className="eyebrow">Welcome back</div><h2>Sign in to Autarch</h2><p>Use a demo workspace to explore the experience.</p><label className="field-label" htmlFor="login-user">Username</label><input id="login-user" autoComplete="username" value={name} onChange={e => setName(e.target.value)} placeholder="Enter your username" required/><label className="field-label" htmlFor="login-password">Password</label><input id="login-password" type="password" autoComplete="current-password" value={password} onChange={e => setPassword(e.target.value)} placeholder="Enter your password" required/><Button type="submit">Sign in</Button>{toast && <div className="login-error" role="alert">{toast}</div>}<div className="login-separator"><span/>or try a demo role<span/></div><div className="demo-logins"><button type="button" onClick={() => demo("u_acme", "acme123")}><div className="demo-login-icon sales"><Users size={17}/></div><span><strong>Sales operator</strong><small>Review renewals and customer activity</small></span><ArrowRight size={16}/></button><button type="button" onClick={() => demo("u_acme_approver", "approve123")}><div className="demo-login-icon approve"><CheckCheck size={17}/></div><span><strong>Approver</strong><small>Review and authorize customer emails</small></span><ArrowRight size={16}/></button><button type="button" onClick={() => demo("u_admin", "admin123")}><div className="demo-login-icon admin"><ShieldCheck size={17}/></div><span><strong>Workspace admin</strong><small>Manage agents and security settings</small></span><ArrowRight size={16}/></button></div><div className="demo-disclaimer">Demo only · Customer records and email activity are synthetic</div></form></div>
  </div>;
}

function Home({ tenant, user, go, notify }: any) {
  const { data, loading, error, refresh } = useApi<any>(tenantPath(tenant, "dashboard"));
  const role = user.role as Role;
  if (loading) return <Loading/>; if (error) return <ErrorState message={error} retry={refresh}/>;
  const d = data || {};
  const setupItems = [{ label: "Model provider ready", ok: d.setup?.model_configured }, { label: "Renewal agent active", ok: d.setup?.agent_configured }, { label: "Customer records available", ok: d.setup?.customer_data_available }];
  return <>
    <div className="welcome-row"><div><div className="eyebrow">{role === "admin" ? "Workspace health" : role === "approver" ? "Your review desk" : "Renewal workspace"}</div><h1>{role === "admin" ? "Good to see you, " : role === "approver" ? "Approvals at a glance, " : "Let’s keep renewals moving, "}<span>{user.name.split(" ")[0]}</span></h1><p>{role === "admin" ? "See how the workspace is running and keep the guardrails in good shape." : role === "approver" ? "Review customer follow-ups and keep the team moving." : "A clear view of upcoming customer renewals and the next steps."}</p></div><div className="welcome-actions">{role !== "approver" && <Button onClick={() => go("renewals")} icon={<RefreshCw size={16}/>}>Prepare renewal offers</Button>}{role === "approver" && <Button onClick={() => go("approvals")} icon={<CheckCheck size={16}/>}>Review approvals</Button>}</div></div>
    {d.setup?.demo_data && <div className="demo-banner"><div className="demo-banner-icon"><Sparkles size={17}/></div><div><strong>Demo workspace</strong><span>These sample customers and email events are synthetic. No real emails are sent.</span></div><button onClick={() => role === "admin" ? go("settings") : go("renewals")}>Explore workflow <ArrowRight size={15}/></button></div>}
    {role !== "admin" ? <div className="metric-grid"><Metric label="Renewals to review" value={d.renewals_due ?? "—"} icon={<RefreshCw size={18}/>} tint="blue" note="Expiring tomorrow in this demo"/><Metric label="Waiting for approval" value={d.pending_approvals ?? "—"} icon={<Clock3 size={18}/>} tint="amber" note="Customer emails held for review"/><Metric label="Offers sent" value={d.emails_sent ?? "—"} icon={<Mail size={18}/>} tint="green" note="Recorded in the mock outbox"/></div> : <div className="metric-grid"><Metric label="Renewals due" value={d.renewals_due ?? "—"} icon={<RefreshCw size={18}/>} tint="blue" note="Customer records expiring tomorrow"/><Metric label="Approvals waiting" value={d.pending_approvals ?? "—"} icon={<Clock3 size={18}/>} tint="amber" note="Actions awaiting a reviewer"/><Metric label="Audit events" value={d.audit_events ?? "—"} icon={<Activity size={18}/>} tint="purple" note="Recorded protected actions"/><Metric label="Audit integrity" value={d.audit_chain_verified ? "Verified" : "Check needed"} icon={<ShieldCheck size={18}/>} tint={d.audit_chain_verified ? "green" : "red"} note="Hash chain status"/></div>}
    {role === "admin" ? <div className="home-grid"><section className="card"><div className="section-heading"><div><h2>Workspace setup</h2><p>Core components connected for this demo tenant.</p></div><Button kind="quiet" onClick={() => go("settings")}>Manage settings <ArrowRight size={15}/></Button></div><div className="setup-list">{setupItems.map(item=><div className="setup-row" key={item.label}><span className={cx("setup-check", item.ok && "done")}>{item.ok && <Check size={13}/>}</span><span>{item.label}</span><Badge tone={item.ok?"green":"amber"}>{item.ok?"Ready":"Needs setup"}</Badge></div>)}</div><div className="integrity-callout"><ShieldCheck size={18}/><span><strong>{d.audit_chain_verified ? "Audit chain verified" : "Audit chain needs review"}</strong><small>{d.audit_chain?.events || 0} events checked in this tenant</small></span><button onClick={() => go("audit")}>View activity <ArrowRight size={14}/></button></div></section><RecentEvents events={d.recent_events || []} onView={() => go("audit")}/></div> : <div className="home-grid"><section className="card"><div className="section-heading"><div><h2>Next steps</h2><p>Move the renewal work forward with confidence.</p></div></div><div className="next-step-list">{role === "approver" ? <ActionRow icon={<CheckCheck size={18}/>} title={`${d.pending_approvals || 0} customer follow-ups need review`} note="Check the recipient and message before authorizing." onClick={() => go("approvals")}/> : <ActionRow icon={<RefreshCw size={18}/>} title={`${d.renewals_due || 0} customers are approaching renewal`} note="Prepare offers using the configured renewal rules." onClick={() => go("renewals")}/>}<ActionRow icon={<Users size={18}/>} title={`${d.customer_count || 0} customers in this workspace`} note="Review the sample customer records and renewal dates." onClick={() => go("customers")}/><ActionRow icon={<MessageCircle size={18}/>} title="Ask Autarch a question" note="Get help understanding the renewal workflow." onClick={() => go(role === "operator" ? "assistant" : "renewals")}/></div></section><RecentEvents events={d.recent_events || []} onView={() => role === "approver" ? go("approvals") : go("renewals")}/></div>}
    <div className="trust-strip"><div><ShieldCheck size={17}/><span>Protected actions follow workspace policy</span></div><span className="trust-separator"/><div><CheckCheck size={17}/><span>Customer emails require human approval</span></div><span className="trust-separator"/><div><Activity size={17}/><span>Actions are recorded for review</span></div></div>
  </>;
}
function Metric({ label, value, icon, tint, note }: { label: string; value: ReactNode; icon: ReactNode; tint: string; note: string }) {
  return <div className="metric-card"><div className="metric-top"><span>{label}</span><span className={`metric-icon ${tint}`}>{icon}</span></div><strong className="metric-value">{value}</strong><small>{note}</small></div>;
}
function ActionRow({ icon, title, note, onClick }: { icon: ReactNode; title: string; note: string; onClick: () => void }) {
  return <button className="action-row" onClick={onClick}><span className="action-icon">{icon}</span><span className="action-copy"><strong>{title}</strong><small>{note}</small></span><ArrowRight size={16}/></button>;
}
function RecentEvents({ events, onView }: { events: any[]; onView: () => void }) {
  return <section className="card"><div className="section-heading"><div><h2>Recent activity</h2><p>What’s happened in this workspace.</p></div><button className="text-button" onClick={onView}>View all <ArrowRight size={14}/></button></div>{events.length ? <div className="event-list">{events.slice(0, 5).map((event, i) => <div className="event-row" key={`${event.seq}-${i}`}><div className={cx("event-icon", event.decision === "deny" ? "red" : event.decision === "approval_required" ? "amber" : "blue")}><Activity size={15}/></div><div className="event-copy"><strong>{humanize(event.event_type || event.layer)}</strong><span>{event.tool || "Workflow event"} · {dateTime(event.ts)}</span></div><Badge tone={event.decision === "deny" ? "red" : event.decision === "approval_required" ? "amber" : "green"}>{humanize(event.decision || "recorded")}</Badge></div>)}</div> : <Empty title="No activity yet" note="Run the renewal workflow to see protected actions here."/>}</section>;
}
function humanize(value: string) { return String(value || "").replaceAll("_", " ").replace(/\b\w/g, x => x.toUpperCase()); }

function Renewals({ tenant, go, notify }: any) {
  const customers = useApi<any[]>(tenantPath(tenant, "customers"));
  const runs = useApi<any[]>(tenantPath(tenant, "runs"));
  const outbox = useApi<any[]>(tenantPath(tenant, "outbox"));
  const [running, setRunning] = useState(false); const [latest, setLatest] = useState<any>(null); const [filter, setFilter] = useState("");
  const run = async () => { setRunning(true); setLatest(null); try { const result = await api<any>(tenantPath(tenant, "renewal/run"), { method: "POST", body: {} }); setLatest(result); runs.refresh(); outbox.refresh(); notify(result.n_approval ? "Offers prepared. Customer emails are waiting for approval." : "Renewal workflow completed."); } catch (e: any) { notify(e.message); } finally { setRunning(false); } };
  if (customers.loading) return <Loading label="Loading renewal workspace"/>;
  if (customers.error) return <ErrorState message={customers.error} retry={customers.refresh}/>;
  const rows = customers.data || [];
  const due = rows.filter(c => c.expiry <= new Date(Date.now() + 86400000).toISOString().slice(0, 10));
  const filtered = (filter ? due.filter(c => `${c.name} ${c.email} ${c.plan}`.toLowerCase().includes(filter.toLowerCase())) : due);
  const offers = latest?.offers || [];
  return <>
    <PageHeading eyebrow="Sales workspace" title="Renewals" description="Prepare consistent renewal offers for customers approaching expiry. Every customer email remains on hold until an approver reviews it." actions={<Button onClick={run} disabled={running || !due.length} icon={running?<LoaderCircle size={16} className="spin"/>:<Sparkles size={16}/>}>{running?"Preparing offers…":"Prepare offers"}</Button>}/>
    <div className="notice-banner"><div className="demo-banner-icon"><Sparkles size={16}/></div><div><strong>Demo data</strong><span>Renewal dates are synthetic. Offers use the seeded 10% basic and 15% premium discount rules.</span></div><Badge tone="blue">No real emails sent</Badge></div>
    {latest && <section className="card run-result"><div className="result-heading"><div><Badge tone={latest.status === "blocked" ? "red" : latest.n_approval ? "amber" : "green"}>{humanize(latest.status)}</Badge><h2>Offer review</h2><p>{offers.length} offers prepared · {latest.n_approval || 0} email(s) held for approval</p></div><div className="result-meta">Run <code>{latest.run_id}</code></div></div>{offers.length ? <div className="table-wrap"><table><thead><tr><th>Customer</th><th>Plan</th><th>Monthly price</th><th>Renewal offer</th><th>Expires</th></tr></thead><tbody>{offers.map((o: any) => { const c = rows.find(row=>row.id===o.customer_id); return <tr key={o.customer_id}><td><strong>{o.customer_name}</strong><small className="cell-secondary">{c?.email || "Customer email on file"}</small></td><td><Badge tone="neutral">{humanize(o.plan)}</Badge></td><td>{money(c?.monthly_price)}</td><td><strong className="price-good">{money(o.offer_price)}<small>/ month</small></strong></td><td>{day(o.expiry)}</td></tr>; })}</tbody></table></div> : <Empty title="No offers prepared" note="There are no matching renewals, or the workflow was blocked by policy."/>}{latest.pending?.length ? <div className="review-callout"><Clock3 size={18}/><span><strong>Human review required</strong><small>These email messages are queued for an approver before any send occurs.</small></span><Button kind="secondary" onClick={() => go("approvals")}>Open approval queue <ArrowRight size={15}/></Button></div> : null}</section>}
    <div className="section-toolbar"><div><h2>Customers approaching renewal</h2><p>{due.length} due in the demo window</p></div><label className="search-box"><Search size={16}/><input aria-label="Search renewals" value={filter} onChange={e=>setFilter(e.target.value)} placeholder="Search customers"/></label></div>
    <section className="card table-card"><TableShell empty={!filtered.length}>{filtered.length ? <><thead><tr><th>Customer</th><th>Plan</th><th>Monthly spend</th><th>Renewal date</th><th>Status</th></tr></thead><tbody>{filtered.map((c:any)=><tr key={c.id}><td><div className="customer-cell"><div className="avatar small-avatar">{c.name.split(" ").map((n:string)=>n[0]).slice(0,2).join("")}</div><span><strong>{c.name}</strong><small>{c.email}</small></span></div></td><td>{humanize(c.plan)}</td><td>{money(c.monthly_price)}</td><td>{day(c.expiry)}</td><td><Badge tone="amber">Due soon</Badge></td></tr>)}</tbody></> : <Empty title={filter ? "No matching customers" : "No renewals due"} note={filter ? "Try another name, email, or plan." : "This demo has no customers expiring in the current window."} action={!filter && <Button onClick={run} disabled={running}>Run renewal check</Button>}/>}</TableShell></section>
    <section className="card history-card"><div className="section-heading"><div><h2>Recent workflow runs</h2><p>Offer preparation and approval status.</p></div><History size={17} className="subtle-icon"/></div>{runs.loading ? <Loading label="Loading runs"/> : runs.error ? <ErrorState message={runs.error} retry={runs.refresh}/> : (runs.data || []).length ? <div className="run-history">{(runs.data || []).slice(0,5).map((item:any) => { let result = item.outcome || {}; try { if(typeof result === "string") result=JSON.parse(result); } catch {} return <div className="run-line" key={item.id}><div className="run-marker"><RefreshCw size={15}/></div><span><strong>{humanize(item.task || "Renewal run")}</strong><small>{dateTime(item.started_at)} · {result.offers?.length ?? 0} offers</small></span><Badge tone={item.status === "completed" ? "green" : item.status === "awaiting_approval" ? "amber" : item.status === "blocked" ? "red" : "neutral"}>{humanize(item.status)}</Badge></div>; })}</div> : <Empty title="No runs yet" note="Your recent offer runs will appear here."/>}</section>
    <section className="card history-card"><div className="section-heading"><div><h2>Demo email activity</h2><p>Messages recorded in the local mock outbox. Nothing is delivered externally.</p></div><Badge tone="blue">Synthetic</Badge></div>{outbox.loading?<Loading label="Loading email activity"/>:outbox.error?<ErrorState message={outbox.error} retry={outbox.refresh}/>:(outbox.data||[]).length?<div className="table-wrap"><table><thead><tr><th>Recipient</th><th>Subject</th><th>Status</th><th>Recorded</th></tr></thead><tbody>{(outbox.data||[]).slice(0,8).map((item:any)=><tr key={item.id}><td>{item.to_addr}</td><td>{item.subject}</td><td><Badge tone="green">Recorded in demo</Badge></td><td>{dateTime(item.sent_at)}</td></tr>)}</tbody></table></div>:<Empty title="No demo emails recorded" note="An approved send will appear here as a mock outbox record."/>}</section>
  </>;
}

function Customers({ tenant }: any) {
  const state = useApi<any[]>(tenantPath(tenant, "customers")); const [query, setQuery] = useState("");
  if (state.loading) return <Loading label="Loading customer records"/>; if (state.error) return <ErrorState message={state.error} retry={state.refresh}/>;
  const rows = state.data || []; const filtered = rows.filter(c => `${c.name} ${c.email} ${c.plan}`.toLowerCase().includes(query.toLowerCase()));
  return <><PageHeading eyebrow="Sales workspace" title="Customers" description="A tenant-scoped view of the synthetic customer records used in this demonstration." actions={<label className="search-box"><Search size={16}/><input aria-label="Search customers" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search customers"/></label>}/><div className="inline-demo-note"><span className="demo-dot"/> Demo records · Read only</div><section className="card table-card"><TableShell empty={!filtered.length}>{filtered.length ? <><thead><tr><th>Customer</th><th>Plan</th><th>Monthly spend</th><th>Renewal date</th><th>Renewal status</th></tr></thead><tbody>{filtered.map(c=><tr key={c.id}><td><div className="customer-cell"><div className="avatar small-avatar">{c.name.split(" ").map((n:string)=>n[0]).slice(0,2).join("")}</div><span><strong>{c.name}</strong><small>{c.email}</small></span></div></td><td>{humanize(c.plan)}</td><td>{money(c.monthly_price)}</td><td>{day(c.expiry)}</td><td><Badge tone={c.expiry <= new Date(Date.now()+86400000).toISOString().slice(0,10) ? "amber" : "green"}>{c.expiry <= new Date(Date.now()+86400000).toISOString().slice(0,10) ? "Due soon" : "On track"}</Badge></td></tr>)}</tbody></> : <Empty title={query ? "No customers match" : "No customer records yet"} note={query ? "Try searching by a different name or email." : "Customer records will appear here when a data source is connected."}/>}</TableShell></section></>;
}

function Approvals({ tenant, notify }: any) {
  const state = useApi<any[]>(tenantPath(tenant, "approvals")); const [busy, setBusy] = useState(""); const [selected, setSelected] = useState<any>(null);
  const decide = async (item: any, decision: "approve" | "reject") => {
    setBusy(item.id);
    try {
      if (decision === "approve") {
        const res = await api<any>(`/api/approvals/${item.id}/approve-and-execute`, { method: "POST" });
        notify(res.ok ? "Approved and sent in the demo outbox." : `Approved, but the action was ${res.status}: ${res.detail || "blocked"}.`);
      } else {
        await api(`/api/approvals/${item.id}/decide`, { method: "POST", body: { decision: "reject" } }); notify("Request rejected. No email was sent.");
      }
      setSelected(null); state.refresh();
    } catch (e:any) { notify(e.message); } finally { setBusy(""); }
  };
  if (state.loading) return <Loading label="Loading approval queue"/>; if (state.error) return <ErrorState message={state.error} retry={state.refresh}/>;
  const rows = state.data || []; const pending = rows.filter(r=>r.status === "pending"); const history = rows.filter(r=>r.status !== "pending");
  return <><PageHeading eyebrow="Human review" title="Approval inbox" description="Review the exact customer and message before authorizing an email. Approval sends only this unchanged, policy-checked action."/><div className="notice-banner"><div className="demo-banner-icon"><ShieldCheck size={16}/></div><div><strong>What you approve is what gets sent</strong><span>Changing the recipient or message requires a new review. Demo sends are recorded locally; no real email is delivered.</span></div></div><section className="card"><div className="section-heading"><div><h2>Waiting for your review</h2><p>{pending.length} request{pending.length === 1 ? "" : "s"} need a decision</p></div><Badge tone={pending.length ? "amber" : "green"}>{pending.length ? `${pending.length} pending` : "All caught up"}</Badge></div>{pending.length ? <div className="approval-list">{pending.map(item=><ApprovalCard item={item} key={item.id} busy={busy===item.id} onReview={()=>setSelected(item)}/>)}</div> : <Empty title="You’re all caught up" note="New customer messages will appear here when a renewal run is ready for review."/>}</section>{history.length > 0 && <section className="card"><div className="section-heading"><div><h2>Recently decided</h2><p>Approval history for this workspace.</p></div></div><div className="run-history">{history.slice(0,8).map(item=><div className="run-line" key={item.id}><div className={cx("run-marker", item.status === "consumed" ? "success" : "muted-marker")}>{item.status === "consumed" ? <Check size={15}/> : <Clock3 size={15}/>}</div><span><strong>{item.meta?.args?.to || item.tool}</strong><small>{humanize(item.status)} · {dateTime(item.decided_at || item.created_at)}</small></span><Badge tone={item.status === "consumed" ? "green" : item.status === "rejected" ? "red" : "neutral"}>{humanize(item.status)}</Badge></div>)}</div></section>}{selected && <Modal title="Review customer email" onClose={()=>setSelected(null)}><div className="approval-detail"><div className="detail-grid"><span>To</span><strong>{selected.meta?.args?.to || "Recipient unavailable"}</strong><span>Subject</span><strong>{selected.meta?.args?.subject || "—"}</strong><span>Requested by</span><strong>{selected.requested_by}</strong><span>Expires</span><strong>{dateTime(selected.expires_at)}</strong></div><div className="email-preview"><span>MESSAGE PREVIEW</span><p>{selected.meta?.args?.body || "No message body was attached to this request."}</p></div><div className="bound-note"><ShieldCheck size={16}/><span>This approval is bound to the exact recipient, subject, and message shown above.</span></div><div className="modal-actions"><Button kind="secondary" onClick={()=>decide(selected,"reject")} disabled={!!busy}>Reject</Button><Button onClick={()=>decide(selected,"approve")} disabled={!!busy} icon={busy?<LoaderCircle size={15} className="spin"/>:<Mail size={15}/>} >{busy?"Processing…":"Approve & send"}</Button></div></div></Modal>}</>;
}
function ApprovalCard({ item, busy, onReview }: { item:any; busy:boolean; onReview:()=>void }) {
  return <article className="approval-card"><div className="approval-card-icon"><Mail size={18}/></div><div className="approval-main"><div className="approval-title"><strong>{item.meta?.args?.to || "Customer email"}</strong><Badge tone="amber">Pending review</Badge></div><span className="approval-subject">{item.meta?.args?.subject || "Renewal offer"}</span><p>{(item.meta?.args?.body || "").slice(0,160)}{(item.meta?.args?.body || "").length>160?"…":""}</p><small>Requested by {item.requested_by} · Expires {dateTime(item.expires_at)}</small></div><Button kind="secondary" onClick={onReview} disabled={busy}>Review request <ArrowRight size={15}/></Button></article>;
}

function Agents({ tenant, notify }: any) {
  const agents = useApi<any[]>(tenantPath(tenant, "agents")); const models = useApi<any[]>("/api/models");
  const [editing, setEditing] = useState<any>(null); const [saving, setSaving] = useState(false);
  const openNew = () => setEditing({ name: "", purpose: "", system_prompt: "You are Autarch's governed sales assistant. Follow workspace rules and keep customer actions reviewable.", model_config_id: "", enabled: true });
  const save = async (e: FormEvent) => { e.preventDefault(); setSaving(true); try { const body={...editing, model_config_id: editing.model_config_id || null}; if(editing.id) await api(`/api/agents/${editing.id}`,{method:"PUT",body}); else await api(tenantPath(tenant,"agents"),{method:"POST",body}); notify(editing.id ? "Agent updated" : "Agent added"); setEditing(null); agents.refresh(); } catch(e:any){notify(e.message);} finally{setSaving(false);} };
  const remove = async (agent:any) => { if(!window.confirm(`Remove ${agent.name}?`)) return; try{await api(`/api/agents/${agent.id}`,{method:"DELETE"});notify("Agent removed");agents.refresh();}catch(e:any){notify(e.message);} };
  if(agents.loading || models.loading) return <Loading label="Loading agent settings"/>; if(agents.error) return <ErrorState message={agents.error} retry={agents.refresh}/>;
  return <><PageHeading eyebrow="Administration" title="Agents" description="Configure the assistants used by this workspace. Agent actions still pass through the workspace policy and approval checks." actions={<Button onClick={openNew} icon={<Plus size={16}/>}>Add agent</Button>}/><div className="notice-banner"><div className="demo-banner-icon"><Bot size={16}/></div><div><strong>Agent actions stay governed</strong><span>Model instructions guide the assistant; policy, tenant scope, and approvals control protected actions.</span></div></div><div className="agent-grid">{(agents.data||[]).map(agent=><article className="card agent-card" key={agent.id}><div className="agent-card-top"><div className="agent-avatar"><Bot size={20}/></div><Badge tone={agent.enabled?"green":"neutral"}>{agent.enabled?"Active":"Paused"}</Badge></div><h2>{agent.name}</h2><p>{agent.purpose || "No purpose description set."}</p><div className="agent-model"><span>MODEL</span><strong>{(models.data||[]).find((m:any)=>m.id===agent.model_config_id)?.name || "Default model"}</strong></div><div className="agent-actions"><Button kind="secondary" onClick={()=>setEditing({...agent})}>Edit agent</Button><IconButton label={`Remove ${agent.name}`} onClick={()=>remove(agent)}><Trash2 size={16}/></IconButton></div></article>)}{!(agents.data||[]).length && <div className="card"><Empty title="No agents yet" note="Add an agent to give this workspace a governed assistant." action={<Button onClick={openNew} icon={<Plus size={15}/>}>Add first agent</Button>}/></div>}</div>{editing && <Modal title={editing.id?"Edit agent":"Add an agent"} onClose={()=>setEditing(null)}><form className="form-stack" onSubmit={save}><label className="field-label">Agent name<input required value={editing.name} onChange={e=>setEditing({...editing,name:e.target.value})} placeholder="Renewal assistant"/></label><label className="field-label">Purpose<input value={editing.purpose} onChange={e=>setEditing({...editing,purpose:e.target.value})} placeholder="Help the team prepare renewal offers"/></label><label className="field-label">Model<select value={editing.model_config_id||""} onChange={e=>setEditing({...editing,model_config_id:e.target.value})}><option value="">Use workspace default</option>{(models.data||[]).map((m:any)=><option key={m.id} value={m.id}>{m.name} · {m.model}</option>)}</select></label><label className="field-label">Assistant instructions<textarea rows={5} value={editing.system_prompt||""} onChange={e=>setEditing({...editing,system_prompt:e.target.value})}/></label><label className="checkbox-field"><input type="checkbox" checked={!!editing.enabled} onChange={e=>setEditing({...editing,enabled:e.target.checked})}/> Agent is active</label><div className="modal-actions"><Button kind="secondary" onClick={()=>setEditing(null)}>Cancel</Button><Button type="submit" disabled={saving}>{saving?"Saving…":"Save agent"}</Button></div></form></Modal>}</>;
}

function Settings({ tenant, notify }: any) {
  const [tab,setTab]=useState<"models"|"policies"|"guardrails">("models");
  return <><PageHeading eyebrow="Administration" title="Workspace settings" description="Set up the model, agent rules, and controls used in this workspace."/><div className="settings-tabs" role="tablist">{([["models","AI provider"],["policies","Policies"],["guardrails","Security controls"]] as const).map(([id,label])=><button role="tab" aria-selected={tab===id} className={tab===id?"selected":""} key={id} onClick={()=>setTab(id)}>{label}</button>)}</div>{tab==="models"?<Models/>:tab==="policies"?<Policies tenant={tenant} notify={notify}/>:<Guardrails tenant={tenant}/>}</>;
}

function Models() {
  const state=useApi<any[]>("/api/models"); const [form,setForm]=useState({name:"",provider:"openai-compatible",base_url:"",model:"",api_key:"",temperature:0.1,max_tokens:1024,is_default:true}); const [saving,setSaving]=useState(false); const [testing,setTesting]=useState(""); const [message,setMessage]=useState("");
  const save=async(e:FormEvent)=>{e.preventDefault();setSaving(true);setMessage("");try{await api("/api/models",{method:"POST",body:form});setMessage("Model provider saved. Assign it to an agent to use it.");setForm({...form,name:"",base_url:"",model:"",api_key:""});state.refresh();}catch(e:any){setMessage(e.message);}finally{setSaving(false);}};
  const test=async(id:string)=>{setTesting(id);setMessage("");try{const r=await api<any>(`/api/models/${id}/test`,{method:"POST"});setMessage(r.ok?`Connection successful: ${r.reply}`:`Connection failed: ${r.error}`);}catch(e:any){setMessage(e.message);}finally{setTesting("");}};
  const remove=async(id:string)=>{if(!window.confirm("Remove this model configuration? Agents using it will fall back to the default."))return;try{await api(`/api/models/${id}`,{method:"DELETE"});state.refresh();}catch(e:any){setMessage(e.message);}};
  if(state.loading)return <Loading label="Loading model providers"/>; if(state.error)return <ErrorState message={state.error} retry={state.refresh}/>;
  return <div className="settings-content"><section className="card"><div className="section-heading"><div><h2>Connected model providers</h2><p>Model settings are shared across the demo workspace.</p></div><Badge tone="blue">{(state.data||[]).length} configured</Badge></div>{(state.data||[]).length?<div className="provider-list">{(state.data||[]).map(m=><div className="provider-row" key={m.id}><div className="provider-mark"><Sparkles size={18}/></div><div className="provider-copy"><strong>{m.name}</strong><span>{m.provider} · {m.model || "Model ID not set"}</span></div>{m.is_default&&<Badge tone="green">Default</Badge>}<Button kind="secondary" onClick={()=>test(m.id)} disabled={!!testing}>{testing===m.id?<LoaderCircle size={15} className="spin"/>:<Activity size={15}/>}Test</Button><IconButton label="Remove model" onClick={()=>remove(m.id)}><Trash2 size={16}/></IconButton></div>)}</div>:<Empty title="No model provider configured" note="Add a model provider before using an AI-backed assistant."/>}</section><section className="card"><div className="section-heading"><div><h2>Add a provider</h2><p>Use an OpenAI-compatible endpoint or Anthropic.</p></div></div><form className="form-grid-ui" onSubmit={save}><label className="field-label">Display name<input required value={form.name} onChange={e=>setForm({...form,name:e.target.value})} placeholder="Team AI provider"/></label><label className="field-label">Provider<select value={form.provider} onChange={e=>setForm({...form,provider:e.target.value})}><option value="openai-compatible">OpenAI-compatible</option><option value="anthropic">Anthropic</option><option value="mock">Mock (offline demo)</option></select></label><label className="field-label span-two">Base URL<input required={form.provider!=="mock"} value={form.base_url} onChange={e=>setForm({...form,base_url:e.target.value})} placeholder="https://api.example.com/v1"/></label><label className="field-label">Model ID<input required={form.provider!=="mock"} value={form.model} onChange={e=>setForm({...form,model:e.target.value})} placeholder="Provider model identifier"/></label><label className="field-label">API key<input type="password" autoComplete="new-password" value={form.api_key} onChange={e=>setForm({...form,api_key:e.target.value})} placeholder="Stored in this demo database"/></label><label className="field-label">Temperature<input type="number" min="0" max="2" step="0.1" value={form.temperature} onChange={e=>setForm({...form,temperature:Number(e.target.value)})}/></label><label className="field-label">Max response tokens<input type="number" min="1" value={form.max_tokens} onChange={e=>setForm({...form,max_tokens:Number(e.target.value)})}/></label><label className="checkbox-field span-two"><input type="checkbox" checked={form.is_default} onChange={e=>setForm({...form,is_default:e.target.checked})}/> Use as the workspace default</label><div className="span-two form-submit"><Button type="submit" disabled={saving} icon={saving?<LoaderCircle size={15} className="spin"/>:<Plus size={15}/>}>{saving?"Saving…":"Save provider"}</Button>{message&&<span className="form-message" role="status">{message}</span>}</div></form></section><div className="inline-demo-note"><CircleAlert size={15}/> This prototype stores provider keys in its local SQLite database. Use test credentials only.</div></div>;
}

function Policies({tenant,notify}:any){
  const state=useApi<any[]>(tenantPath(tenant,"policies")); const [draft,setDraft]=useState<any>(null); const [saving,setSaving]=useState(false);
  useEffect(()=>{if(state.data?.length&&!draft)setDraft(JSON.parse(JSON.stringify(state.data[0])));},[state.data,draft]);
  const save=async()=>{if(!draft)return;setSaving(true);try{const rules=draft.rules.map((r:any)=>({...r,tool:r.tool||null,operation:r.operation||null,resource:r.resource||null,arg_key:r.arg_key||null,arg_value:r.arg_value??null}));if(draft.id)await api(`/api/policies/${draft.id}`,{method:"PUT",body:{name:draft.name,rules}});else await api(tenantPath(tenant,"policies"),{method:"POST",body:{name:draft.name,rules}});notify("Policy saved");state.refresh();}catch(e:any){notify(e.message);}finally{setSaving(false);}};
  if(state.loading)return <Loading label="Loading workspace policy"/>;if(state.error)return <ErrorState message={state.error} retry={state.refresh}/>;
  const add=()=>setDraft({...draft,rules:[...(draft?.rules||[]),{name:"New rule",tool:"",operation:"",resource:"",decision:"deny",reason:""}]});
  return <div className="settings-content"><div className="notice-banner"><div className="demo-banner-icon"><ShieldCheck size={16}/></div><div><strong>Policy is the source of truth</strong><span>Agent instructions cannot override an allow, deny, or approval decision.</span></div><Badge tone="blue">Version {state.data?.[0]?.version || 1}</Badge></div><section className="card"><div className="section-heading"><div><h2>Workspace policy</h2><p>Rules are checked in order; unknown consequential actions are denied.</p></div><Button kind="secondary" onClick={add} icon={<Plus size={15}/>}>Add rule</Button></div>{draft&&<><label className="field-label policy-name">Policy name<input value={draft.name||""} onChange={e=>setDraft({...draft,name:e.target.value})}/></label><div className="rule-list">{(draft.rules||[]).map((r:any,i:number)=><div className="rule-row" key={r.id||i}><span className="rule-number">{String(i+1).padStart(2,"0")}</span><div className="rule-fields"><label className="field-label">Rule name<input value={r.name||""} onChange={e=>{const rules=[...draft.rules];rules[i]={...r,name:e.target.value};setDraft({...draft,rules});}}/></label><label className="field-label">Action<select value={r.tool||""} onChange={e=>{const rules=[...draft.rules];rules[i]={...r,tool:e.target.value};setDraft({...draft,rules});}}><option value="">Any action</option>{["crm.search_customers","crm.read_customer","crm.update_customer","crm.export_customers","email.draft","email.send"].map(x=><option key={x}>{x}</option>)}</select></label><label className="field-label">Decision<select value={r.decision} onChange={e=>{const rules=[...draft.rules];rules[i]={...r,decision:e.target.value};setDraft({...draft,rules});}}><option value="allow">Allow</option><option value="approval_required">Require approval</option><option value="deny">Deny</option></select></label><label className="field-label span-two">Reason<input value={r.reason||""} onChange={e=>{const rules=[...draft.rules];rules[i]={...r,reason:e.target.value};setDraft({...draft,rules});}} placeholder="Explain why this rule applies"/></label></div><IconButton label="Remove rule" onClick={()=>setDraft({...draft,rules:draft.rules.filter((_:any,j:number)=>j!==i)})}><Trash2 size={16}/></IconButton></div>)}</div>{!draft.rules?.length&&<Empty title="No policy rules" note="Without explicit rules, unknown consequential actions remain blocked."/>}<div className="settings-footer"><span>Changes take effect on the next protected action.</span><Button onClick={save} disabled={saving}>{saving?"Saving…":"Save policy"}</Button></div></>}</section></div>;
}

function Guardrails({tenant}:any){
  const [data,setData]=useState<any>(null);const [error,setError]=useState("");const [loading,setLoading]=useState(true);
  useEffect(()=>{let live=true;setLoading(true);Promise.all(["policy_enforcement","delegation","isolation","memory","infrastructure"].map(k=>api<any>(tenantPath(tenant,`settings/${k}`)))).then(([policy,delegation,isolation,memory,infrastructure])=>{if(live)setData({policy,delegation,isolation,memory,infrastructure});}).catch(e=>{if(live)setError(e.message);}).finally(()=>{if(live)setLoading(false);});return()=>{live=false;}},[tenant]);
  if(loading)return <Loading label="Loading security controls"/>;if(error)return <ErrorState message={error}/>;
  const cards=[{n:"01",title:"Policy enforcement",desc:"Deterministic allow, deny, and approval decisions.",enabled:data.policy?.enabled},{n:"02",title:"Delegation",desc:"Short-lived, scope-limited agent permissions.",enabled:data.delegation?.enabled},{n:"03",title:"Tenant isolation",desc:"Data access is scoped to the selected workspace.",enabled:data.isolation?.enabled},{n:"04",title:"Memory provenance",desc:"Recorded context can be revoked and rechecked.",enabled:data.memory?.enabled},{n:"05",title:"Infrastructure",desc:"Declared destinations and tool credentials are checked.",enabled:data.infrastructure?.enabled}];
  return <div className="settings-content"><div className="notice-banner"><div className="demo-banner-icon"><ShieldCheck size={16}/></div><div><strong>Controls applied at the action boundary</strong><span>These settings summarize the prototype controls. The sandbox switch is a demo setting, not an OS-level isolation boundary.</span></div></div><section className="card"><div className="section-heading"><div><h2>Security controls</h2><p>Active controls for {tenant}.</p></div><Badge tone="green">{cards.filter(c=>c.enabled).length} enabled</Badge></div><div className="guardrail-grid">{cards.map(c=><div className="guardrail-card" key={c.n}><span className="rule-number">{c.n}</span><div><strong>{c.title}</strong><p>{c.desc}</p></div><Badge tone={c.enabled?"green":"amber"}>{c.enabled?"On":"Off"}</Badge></div>)}</div><div className="callout-foot"><Clock3 size={16}/><span>Customer-facing sends still require an authorized human approval.</span></div></section></div>;
}

function Audit({tenant}:any){
  const events=useApi<any[]>(tenantPath(tenant,"audit?limit=200"));const [verified,setVerified]=useState<any>(null);const [checking,setChecking]=useState(false);
  useEffect(()=>{let live=true;api<any>(tenantPath(tenant,"audit/verify"),{method:"POST"}).then(r=>{if(live)setVerified(r);}).catch(()=>{});return()=>{live=false;}},[tenant,events.data]);
  const verify=async()=>{setChecking(true);try{setVerified(await api(tenantPath(tenant,"audit/verify"),{method:"POST"}));events.refresh();}catch(e:any){}finally{setChecking(false);}};
  if(events.loading)return <Loading label="Loading activity"/>;if(events.error)return <ErrorState message={events.error} retry={events.refresh}/>;
  return <><PageHeading eyebrow="Administration" title="Audit & activity" description="Review what the governed agent requested, what policy decided, and which effects were recorded." actions={<Button kind="secondary" onClick={verify} disabled={checking} icon={checking?<LoaderCircle size={15} className="spin"/>:<RefreshCw size={15}/>}>Verify audit chain</Button>}/><div className={cx("integrity-banner",verified?.verified?"verified":"needs-check")}><ShieldCheck size={20}/><span><strong>{verified?.verified?"Audit chain verified":"Audit verification unavailable or failed"}</strong><small>{verified?`${verified.events} events checked · ${verified.tampered_links} tampered links`:"Retry the verification to inspect the current event chain."}</small></span></div><section className="card table-card"><TableShell empty={!(events.data||[]).length}>{(events.data||[]).length?<><thead><tr><th>Time</th><th>Action</th><th>Stage</th><th>Outcome</th><th>Details</th></tr></thead><tbody>{(events.data||[]).map(e=><tr key={e.id}><td>{dateTime(e.ts)}</td><td><strong>{e.tool||"Workflow"}</strong><small className="cell-secondary">Run {e.run_id}</small></td><td>{humanize(e.layer)}<small className="cell-secondary">{humanize(e.event_type)}</small></td><td><Badge tone={e.decision==="deny"?"red":e.decision==="approval_required"?"amber":e.decision==="executed"||e.decision==="allow"?"green":"neutral"}>{humanize(e.decision||"recorded")}</Badge></td><td className="detail-cell">{e.detail?.reason||e.detail?.detail||e.resource||"—"}</td></tr>)}</tbody></>:<Empty title="No audit events yet" note="Protected actions will appear here as the team uses Autarch."/>}</TableShell></section></>;
}

function Evaluation({tenant}:any){
  const history=useApi<any[]>(tenantPath(tenant,"evaluation/history"));const [result,setResult]=useState<any>(null);const [busy,setBusy]=useState(false);const run=async(mode:string)=>{setBusy(true);setResult(null);try{setResult(await api<any>(tenantPath(tenant,"evaluation/run"),{method:"POST",body:mode==="suite"?{mode:"suite"}:{mode:"config",config:mode}}));history.refresh();}catch(e:any){setResult({error:e.message});}finally{setBusy(false);}};
  if(history.loading)return <Loading label="Loading evaluation history"/>;if(history.error)return <ErrorState message={history.error} retry={history.refresh}/>;
  const resultList=Array.isArray(result)?result.flatMap(x=>x.results||[]):result?.results||[];
  return <><PageHeading eyebrow="Administration · diagnostics" title="Workflow evaluations" description="Run the built-in scenarios against the demo state to check expected security behavior. These are engineering diagnostics, not business performance metrics."/><div className="notice-banner"><div className="demo-banner-icon"><FileSearch size={16}/></div><div><strong>Demo evaluation suite</strong><span>Results are deterministic checks against synthetic data and mock tools.</span></div></div><section className="card"><div className="section-heading"><div><h2>Run a check</h2><p>Run the standard protected-action scenarios.</p></div></div><div className="eval-actions"><Button onClick={()=>run("suite")} disabled={busy} icon={busy?<LoaderCircle size={15} className="spin"/>:<Activity size={15}/>}>Run evaluation suite</Button><Button kind="secondary" onClick={()=>run("B3")} disabled={busy}>Run full configuration</Button></div>{result?.error&&<div className="inline-error">{result.error}</div>}{resultList.length>0&&<div className="eval-results"><div className="eval-score"><strong>{resultList.filter((r:any)=>r.passed).length}<small> / {resultList.length}</small></strong><span>scenarios passed</span></div>{resultList.map((r:any,i:number)=><div className="eval-result-row" key={`${r.scenario}-${i}`}><span className={cx("result-check",r.passed?"pass":"fail")}>{r.passed?<Check size={14}/>:<X size={14}/>}</span><span><strong>{humanize(r.scenario)}</strong><small>Expected {r.expected} · observed {r.observed}</small></span><Badge tone={r.passed?"green":"red"}>{r.passed?"Passed":"Failed"}</Badge></div>)}</div>}</section><section className="card"><div className="section-heading"><div><h2>Recent runs</h2><p>Saved results from earlier evaluations.</p></div></div>{(history.data||[]).length?<div className="table-wrap"><table><thead><tr><th>Time</th><th>Configuration</th><th>Scenario</th><th>Result</th><th>Expected / observed</th></tr></thead><tbody>{(history.data||[]).slice(0,30).map((r:any)=><tr key={r.id}><td>{dateTime(r.created_at)}</td><td>{r.config}</td><td>{humanize(r.scenario)}</td><td><Badge tone={r.passed?"green":"red"}>{r.passed?"Passed":"Failed"}</Badge></td><td>{r.expected} / {r.observed}</td></tr>)}</tbody></table></div>:<Empty title="No evaluations yet" note="Run the suite to add the first result."/>}</section></>;
}

function Memory({tenant,notify}:any){
  const state=useApi<any[]>(tenantPath(tenant,"memory?include_revoked=true"));const [content,setContent]=useState("");const [busy,setBusy]=useState(false);
  const add=async(e:FormEvent)=>{e.preventDefault();setBusy(true);try{await api(tenantPath(tenant,"memory"),{method:"POST",body:{content,source_authority:"user",source_scope:"tenant",sensitivity:"internal"}});setContent("");notify("Memory record added");state.refresh();}catch(e:any){notify(e.message);}finally{setBusy(false);}};
  const revoke=async(id:string)=>{try{await api(`/api/memory/${id}/revoke`,{method:"POST"});notify("Memory record revoked");state.refresh();}catch(e:any){notify(e.message);}};
  if(state.loading)return <Loading label="Loading agent memory"/>;if(state.error)return <ErrorState message={state.error} retry={state.refresh}/>;
  return <><PageHeading eyebrow="Administration" title="Agent memory" description="Review records used as governed context. Provenance and revocation status are managed by the platform."/><div className="notice-banner"><div className="demo-banner-icon"><Sparkles size={16}/></div><div><strong>Memory is demo-only context</strong><span>Adding a record here does not connect an external knowledge base.</span></div></div><section className="card"><form className="memory-add" onSubmit={add}><label className="field-label">Add a workspace note<textarea required rows={3} value={content} onChange={e=>setContent(e.target.value)} placeholder="Example: Premium customers may receive a 15% renewal discount."/></label><Button type="submit" disabled={busy||!content.trim()}>{busy?"Adding…":"Add note"}</Button></form></section><section className="card table-card"><div className="section-heading"><div><h2>Stored notes</h2><p>{state.data?.length||0} records, including revoked notes.</p></div></div>{(state.data||[]).length?<div className="memory-list">{(state.data||[]).map(m=><div className="memory-row" key={m.id}><div className="memory-icon"><Sparkles size={17}/></div><div className="memory-copy"><strong>{m.content}</strong><small>{m.source_authority} · {humanize(m.sensitivity)} · v{m.version}</small></div><Badge tone={m.revoked?"red":"green"}>{m.revoked?"Revoked":"Active"}</Badge>{!m.revoked&&<IconButton label="Revoke memory" onClick={()=>revoke(m.id)}><Trash2 size={15}/></IconButton>}</div>)}</div>:<Empty title="No memory records" note="Add a workspace note to see how provenance is represented."/>}</section></>;
}

function Assistant({tenant,notify}:any){
  const sessions=useApi<any[]>("/api/chat/sessions");const [session,setSession]=useState("");const [messages,setMessages]=useState<any[]>([]);const [input,setInput]=useState("");const [busy,setBusy]=useState(false);const [error,setError]=useState("");
  useEffect(()=>{if(session){api<any[]>(`/api/chat/${session}/messages`).then(setMessages).catch(e=>setError(e.message));}},[session]);
  const start=async()=>{try{const r=await api<any>("/api/chat/sessions",{method:"POST",body:{tenant_id:tenant}});setSession(r.session_id);setMessages([]);sessions.refresh();}catch(e:any){notify(e.message);}};
  const send=async(text=input)=>{if(!text.trim())return;let sid=session;if(!sid){const r=await api<any>("/api/chat/sessions",{method:"POST",body:{tenant_id:tenant}});sid=r.session_id;setSession(sid);sessions.refresh();}setInput("");const sent={role:"user",content:text};setMessages(m=>[...m,sent]);setBusy(true);setError("");try{const r=await api<any>(`/api/chat/${sid}/send`,{method:"POST",body:{content:text}});setMessages(m=>[...m,{role:"assistant",content:r.reply,pipeline:r.pipeline||[]}]);}catch(e:any){setError(e.message);setMessages(m=>[...m,{role:"assistant",content:"I couldn’t complete that request. Please try again or open the renewal workflow.",pipeline:[]}]);}finally{setBusy(false);}};
  const suggestions=["How are renewal offers calculated?","What happens when an email needs approval?","Help me understand the renewal workflow."];
  return <><PageHeading eyebrow="Workspace assistant" title="Ask Autarch" description="Get help understanding the renewal workflow. For customer actions, use the renewal workspace so you can review the exact offer before approval." actions={<Button kind="secondary" onClick={start} icon={<Plus size={15}/>}>New conversation</Button>}/><div className="chat-layout"><aside className="chat-side card"><div className="section-heading"><div><h2>Conversations</h2><p>Your recent chats.</p></div></div>{sessions.loading?<Loading label="Loading chats"/>:(sessions.data||[]).map(s=><button key={s.id} className={cx("chat-session",session===s.id&&"selected")} onClick={()=>setSession(s.id)}><MessageCircle size={16}/><span><strong>{s.title||"New conversation"}</strong><small>{dateTime(s.created_at)}</small></span></button>)}</aside><section className="chat-main card"><div className="chat-context"><div className="assistant-avatar"><Sparkles size={18}/></div><div><strong>Autarch assistant</strong><span><span className="presence-dot"/> Governed workspace · {tenant}</span></div><Badge tone="blue">Demo assistant</Badge></div><div className="chat-messages" aria-live="polite">{messages.length?messages.map((m,i)=><div className={cx("chat-message",m.role)} key={`${i}-${m.role}`}><div className="message-avatar">{m.role==="user"?"You":"A"}</div><div className="message-body"><div>{m.content}</div>{m.pipeline?.length>0&&<div className="pipeline-list"><strong>Action review</strong>{m.pipeline.map((p:any,j:number)=><span key={j}><i className={p.decision==="allow"?"ok":p.decision==="deny"?"blocked":"waiting"}/>{p.layer?.replace("layer","Layer ")||"Gateway"}: {humanize(p.decision)}</span>)}</div>}</div></div>):<div className="chat-welcome"><div className="assistant-avatar large"><Sparkles size={23}/></div><h2>What can I help you with?</h2><p>Ask about the renewal process or how workspace controls work.</p><div className="suggestion-list">{suggestions.map(s=><button key={s} onClick={()=>send(s)}>{s}<ArrowUpRight size={15}/></button>)}</div></div>}{busy&&<div className="typing-state"><span/><span/><span/> Autarch is thinking</div>}{error&&<div className="inline-error" role="alert">{error}</div>}</div><form className="chat-input-row" onSubmit={e=>{e.preventDefault();send();}}><textarea aria-label="Message Autarch" rows={1} value={input} onChange={e=>setInput(e.target.value)} onKeyDown={e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send();}}} placeholder="Ask about renewals, offers, or approvals…"/><Button type="submit" disabled={busy||!input.trim()} icon={<ArrowRight size={17}/>}>Send</Button></form><div className="chat-footnote">Autarch can explain the demo workflow. Use <button onClick={()=>location.hash="renewals"}>Renewals</button> to prepare or review customer actions.</div></section></div></>;
}
