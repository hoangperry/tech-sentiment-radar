import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  BookOpen,
  Bot,
  Cpu,
  LayoutDashboard,
  Radio,
  RotateCcw,
  Search,
  ShieldAlert,
  Sparkles,
  TrendingDown,
  X,
} from "lucide-react";
import {
  AppShell,
  type AppShellGroup,
  type SidebarNode,
  type SidebarWorkspace,
} from "@/components/ui/knowns/blocks/app-shell/app-shell";
import { useReadingComfort } from "@/components/ui/knowns/blocks/account/reading-comfort/reading-comfort";
import { Badge } from "@/components/ui/knowns/badge";
import { Button } from "@/components/ui/knowns/button";
import { Card } from "@/components/ui/knowns/card";
import { SegmentedControl } from "@/components/ui/knowns/segmented-control";
import { Skeleton, SkeletonText } from "@/components/ui/knowns/skeleton";
import { StatusDot, type StatusDotState } from "@/components/ui/knowns/status-dot";
import { EclipseOrbIcon } from "@/components/ui/knowns/theme-morph-toggle/theme-morph-toggle";
import { AnalyticsPair } from "@/components/radar/AnalyticsPair";
import { KpiStrip } from "@/components/radar/KpiStrip";
import { MethodologySection } from "@/components/radar/MethodologySection";
import { Observatory } from "@/components/radar/Observatory";
import { SignalFeed } from "@/components/radar/SignalFeed";
import { SignalInspectorSheet } from "@/components/radar/SignalInspectorSheet";
import type {
  IssueManifestItem,
  RadarNiche,
  RadarPayload,
  RadarProfile,
  RadarSignal,
} from "@/types/radar";

type KnStyle = "ink" | "swiss";
type SectionId = "overview" | "labs-decay" | "agents-local" | "signals" | "methodology";

const STYLE_STORAGE_KEY = "radar.kn-style";

const SECTION_LABELS: Record<SectionId, string> = {
  overview: "Tổng quan",
  "labs-decay": "AI Labs & Decay",
  "agents-local": "Agents & Local",
  signals: "Tín hiệu",
  methodology: "Phương pháp",
};

function readInitialStyle(): KnStyle {
  try {
    const saved = window.localStorage.getItem(STYLE_STORAGE_KEY);
    if (saved === "swiss" || saved === "ink") return saved;
  } catch {
    // Ignore storage errors in restricted contexts
  }
  return "ink";
}

function applyKnStyle(style: KnStyle) {
  const html = document.documentElement;
  html.setAttribute("data-theme-switching", "");
  html.setAttribute("data-kn-style", style);
  html.classList.toggle("dark", style === "ink");
  try {
    window.localStorage.setItem(STYLE_STORAGE_KEY, style);
  } catch {
    // Ignore storage errors
  }
  requestAnimationFrame(() => {
    html.removeAttribute("data-theme-switching");
  });
}

function healthToDotState(status: string): StatusDotState {
  if (status === "ok") return "finished";
  if (status === "degraded") return "blocked";
  return "failed";
}

function normalizeIssuePath(rawPath: string): string {
  if (rawPath.startsWith("./") || rawPath.startsWith("/")) return rawPath;
  if (rawPath.startsWith("data/")) return `./${rawPath}`;
  return `./data/${rawPath}`;
}

export function App() {
  const [style, setStyle] = useState<KnStyle>(() => readInitialStyle());
  const { settings: comfort, setFontSize } = useReadingComfort({
    storageKey: "radar.reading-comfort",
    defaultSettings: { theme: "dark", fontSize: "default", zoom: 100 },
  });

  const [manifest, setManifest] = useState<IssueManifestItem[]>([]);
  const [selectedIssueDate, setSelectedIssueDate] = useState<string>("");
  const [payload, setPayload] = useState<RadarPayload | null>(null);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [activeSection, setActiveSection] = useState<SectionId>("overview");
  const [observatoryTab, setObservatoryTab] = useState<"labs" | "ecosystem">("labs");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [selectedNiche, setSelectedNiche] = useState<"all" | RadarNiche>("all");
  const [selectedProfile, setSelectedProfile] = useState<"all" | RadarProfile>("all");
  const [sortBy, setSortBy] = useState<"score" | "date">("score");
  const [inspectedSignal, setInspectedSignal] = useState<RadarSignal | null>(null);

  const searchInputRef = useRef<HTMLInputElement>(null);

  // Sync Knowns UI style attribute + dark class on <html>
  useEffect(() => {
    applyKnStyle(style);
  }, [style]);

  // Sync ReadingComfort text scale attribute on <html> (floor >= 12px)
  const readingScale = comfort.fontSize === "comfortable" ? "large" : "normal";
  useEffect(() => {
    document.documentElement.setAttribute("data-reading-scale", readingScale);
  }, [readingScale]);

  // Global "/" keyboard shortcut focuses instant search
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key !== "/" || e.metaKey || e.ctrlKey || e.altKey) return;
      const target = e.target as HTMLElement | null;
      const tag = target?.tagName?.toLowerCase();
      if (tag === "input" || tag === "textarea" || tag === "select" || target?.isContentEditable) {
        return;
      }
      e.preventDefault();
      searchInputRef.current?.focus();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const loadIssueData = useCallback(async (issuePath?: string) => {
    setLoading(true);
    setError(null);
    try {
      const targetUrl = issuePath ? normalizeIssuePath(issuePath) : "./data/latest.json";
      const [dataResp, indexResp] = await Promise.all([
        fetch(targetUrl, { cache: "no-store" }),
        issuePath ? Promise.resolve(null) : fetch("./data/index.json", { cache: "no-store" }).catch(() => null),
      ]);
      if (!dataResp.ok) {
        throw new Error(`Không thể tải dữ liệu (${dataResp.status} ${dataResp.statusText})`);
      }
      const nextPayload = (await dataResp.json()) as RadarPayload;
      setPayload(nextPayload);
      setSelectedIssueDate(nextPayload.run_date);

      if (indexResp && indexResp.ok) {
        const list = (await indexResp.json()) as IssueManifestItem[];
        if (Array.isArray(list) && list.length > 0) {
          setManifest(list);
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Lỗi tải dữ liệu bảng tin.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadIssueData();
  }, [loadIssueData]);

  const handleIssueChange = useCallback(
    (dateId: string) => {
      const found = manifest.find((m) => m.date === dateId);
      setSelectedIssueDate(dateId);
      if (found) {
        void loadIssueData(found.path);
      } else {
        void loadIssueData(`./data/issues/${dateId}.json`);
      }
    },
    [manifest, loadIssueData],
  );

  const filteredSignals = useMemo(() => {
    if (!payload) return [];
    const q = searchQuery.trim().toLowerCase();
    const list = payload.signals.filter((sig) => {
      if (selectedNiche !== "all" && sig.niche !== selectedNiche) return false;
      if (selectedProfile !== "all" && sig.profile !== selectedProfile) return false;
      if (q) {
        const haystack = `${sig.title} ${sig.fact} ${sig.takeaway} ${sig.source} ${sig.niche_label} ${sig.profile}`.toLowerCase();
        if (!haystack.includes(q)) return false;
      }
      return true;
    });
    const sorted = [...list];
    if (sortBy === "date") {
      sorted.sort((a, b) => b.date.localeCompare(a.date) || b.score - a.score);
    } else {
      sorted.sort((a, b) => b.score - a.score || b.date.localeCompare(a.date));
    }
    return sorted;
  }, [payload, searchQuery, selectedNiche, selectedProfile, sortBy]);

  const resetFilters = useCallback(() => {
    setSearchQuery("");
    setSelectedNiche("all");
    setSelectedProfile("all");
  }, []);

  const handleNavigate = useCallback((node: SidebarNode) => {
    const id = node.id;
    if (id.startsWith("niche:")) {
      const niche = id.slice("niche:".length) as RadarNiche;
      setSelectedNiche(niche);
      setActiveSection("signals");
      document.getElementById("section-signals")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }

    const sec = id as SectionId;
    setActiveSection(sec);
    if (sec === "labs-decay") {
      setObservatoryTab("labs");
      document.getElementById("section-observatory")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (sec === "agents-local") {
      setObservatoryTab("ecosystem");
      document.getElementById("section-observatory")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (sec === "signals") {
      document.getElementById("section-signals")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    if (sec === "methodology") {
      document.getElementById("section-methodology")?.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }, []);

  const workspaces: SidebarWorkspace[] = useMemo(() => {
    if (manifest.length > 0) {
      return manifest.map((item) => ({
        id: item.date,
        name: `Tech Radar · ${item.date}`,
        description: `${item.signal_count} tín hiệu · ${item.new_count} mới`,
        icon: <Radio className="size-4" />,
      }));
    }
    const fallbackDate = payload?.run_date ?? "latest";
    return [
      {
        id: fallbackDate,
        name: `Tech Radar · ${fallbackDate}`,
        description: payload ? `${payload.signals.length} tín hiệu` : "Đang tải kỳ bản tin",
        icon: <Radio className="size-4" />,
      },
    ];
  }, [manifest, payload]);

  const navItems: SidebarNode[] = useMemo(
    () => [
      { id: "overview", label: "Tổng quan", icon: <LayoutDashboard className="size-4" /> },
      { id: "labs-decay", label: "AI Labs & Decay", icon: <TrendingDown className="size-4" /> },
      { id: "agents-local", label: "Agents & Local", icon: <Activity className="size-4" /> },
      {
        id: "signals",
        label: "Tín hiệu",
        icon: <Sparkles className="size-4" />,
        badge: payload ? (
          <span className="radar-num rounded-md bg-muted px-1.5 py-0.5 text-[12px] font-medium text-muted-foreground">
            {payload.signals.length}
          </span>
        ) : undefined,
      },
      { id: "methodology", label: "Phương pháp", icon: <BookOpen className="size-4" /> },
    ],
    [payload],
  );

  const nicheGroups: AppShellGroup[] = useMemo(() => {
    const counts = payload?.niche_counts;
    const countChip = (n: number | undefined) => (
      <span className="radar-num rounded-md bg-muted px-1.5 py-0.5 text-[12px] font-medium text-muted-foreground">
        {n ?? 0}
      </span>
    );
    return [
      {
        id: "niches",
        label: "4 Niche theo dõi",
        collapsible: true,
        items: [
          { id: "niche:agents", label: "Coding Agents", icon: <Bot className="size-4" />, badge: countChip(counts?.agents) },
          { id: "niche:local", label: "Local LLM", icon: <Cpu className="size-4" />, badge: countChip(counts?.local) },
          { id: "niche:labs", label: "AI Labs", icon: <Sparkles className="size-4" />, badge: countChip(counts?.labs) },
          { id: "niche:security", label: "Infra & Security", icon: <ShieldAlert className="size-4" />, badge: countChip(counts?.security) },
        ],
      },
    ];
  }, [payload]);

  const activeNavId =
    activeSection === "signals" && selectedNiche !== "all" ? `niche:${selectedNiche}` : activeSection;

  const sidebarFooter = (
    <div className="flex flex-col gap-2.5 px-1 py-1" data-source-health="">
      <div className="flex items-center justify-between gap-2">
        <span className="inline-flex items-center gap-2 text-[12px] font-semibold text-foreground">
          <StatusDot
            state={payload && payload.warnings.length === 0 ? "finished" : "blocked"}
            pulse={false}
            label="Trạng thái pipeline"
          />
          Sức khỏe nguồn
        </span>
        {payload && (
          <span className="radar-num text-[12px] text-muted-foreground">
            #{String(payload.issue_number).padStart(2, "0")}
          </span>
        )}
      </div>

      {payload?.source_health && payload.source_health.length > 0 ? (
        <ul className="flex flex-col gap-1.5">
          {payload.source_health.map((src) => (
            <li
              key={src.id}
              className="flex items-center justify-between gap-2 text-[12px] text-muted-foreground"
            >
              <span className="inline-flex min-w-0 items-center gap-2">
                <StatusDot
                  state={healthToDotState(src.status)}
                  pulse={false}
                  label={`${src.label}: ${src.status}`}
                />
                <span className="truncate">{src.label}</span>
              </span>
              <span className="radar-num shrink-0 font-medium text-foreground">{src.count}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[12px] text-muted-foreground">Đang kiểm tra nguồn dữ liệu…</p>
      )}
    </div>
  );

  const topbarActions = (
    <div className="flex min-w-0 items-center gap-1.5 sm:gap-2">
      {/* Instant search input (/ keyboard shortcut + clear button) */}
      <div className="relative flex items-center">
        <Search
          aria-hidden="true"
          className="pointer-events-none absolute left-2.5 size-3.5 text-muted-foreground"
        />
        <input
          ref={searchInputRef}
          type="search"
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
          placeholder="Tìm (/)"
          aria-label="Tìm kiếm tín hiệu"
          data-radar-search=""
          className="h-8 w-[104px] rounded-lg border border-border bg-card pl-7 pr-7 text-[12.5px] text-foreground placeholder:text-muted-foreground outline-none transition-colors focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/40 sm:w-44 md:w-56"
        />
        {searchQuery.length > 0 && (
          <button
            type="button"
            onClick={() => {
              setSearchQuery("");
              searchInputRef.current?.focus();
            }}
            aria-label="Xóa từ khóa tìm kiếm"
            data-search-clear=""
            className="absolute right-1.5 grid size-5 cursor-pointer place-items-center rounded-sm text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="size-3.5" aria-hidden="true" />
          </button>
        )}
      </div>

      {/* ReadingComfort text scale control (Chuẩn / Lớn, floor >= 12px) */}
      <div className="hidden sm:block" data-reading-comfort-control="">
        <SegmentedControl
          aria-label="Cỡ chữ đọc"
          size="sm"
          value={readingScale}
          onValueChange={(v) => setFontSize(v === "large" ? "comfortable" : "default")}
          options={[
            { value: "normal", label: "Chuẩn" },
            { value: "large", label: "Lớn" },
          ]}
        />
      </div>
      <Button
        size="sm"
        variant="secondary"
        onClick={() => setFontSize(readingScale === "large" ? "default" : "comfortable")}
        aria-label="Chuyển cỡ chữ đọc"
        className="px-2 text-[12px] sm:hidden"
      >
        {readingScale === "large" ? "A+" : "Aa"}
      </Button>

      {/* Ink <-> Swiss style/theme toggle with explicit style label */}
      <button
        type="button"
        role="switch"
        aria-checked={style === "ink"}
        aria-label={`Chuyển giao diện (hiện tại: ${style === "ink" ? "Ink tối" : "Swiss sáng"})`}
        data-style-toggle=""
        data-current-style={style}
        onClick={() => setStyle((prev) => (prev === "ink" ? "swiss" : "ink"))}
        className="inline-flex h-8 shrink-0 cursor-pointer items-center gap-1.5 rounded-lg border border-border bg-card px-2.5 text-[12.5px] font-medium text-foreground transition-colors duration-(--kn-dur-fast) hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      >
        <EclipseOrbIcon dark={style === "ink"} className="size-4" />
        <span>{style === "ink" ? "Ink" : "Swiss"}</span>
      </button>
    </div>
  );

  return (
    <>
      <a href="#radar-main-content" className="radar-skip-link">
        Chuyển thẳng đến nội dung chính
      </a>

      <AppShell
        label="Điều hướng Radar"
        sidebarWidth={240}
        mobileBelow={768}
        storageKey="radar-knowns-shell"
        workspaces={workspaces}
        workspace={selectedIssueDate || workspaces[0]?.id}
        onWorkspaceChange={handleIssueChange}
        nav={navItems}
        groups={nicheGroups}
        active={activeNavId}
        onSelect={handleNavigate}
        sidebarFooter={sidebarFooter}
        breadcrumb={[
          { label: "Tech Radar" },
          { label: SECTION_LABELS[activeSection] },
        ]}
        onHome={() => {
          setActiveSection("overview");
          setSelectedNiche("all");
        }}
        actions={topbarActions}
      >
        <div
          id="radar-main-content"
          className="mx-auto flex w-full max-w-[1320px] flex-col gap-7 px-4 py-5 sm:px-6 sm:py-6"
        >
          {/* Loading state */}
          {loading && !payload && (
            <div className="flex flex-col gap-5" data-loading-skeleton="">
              <div className="flex flex-col gap-2">
                <Skeleton className="h-4 w-44" />
                <Skeleton className="h-8 w-80 max-w-full" />
              </div>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
                {[0, 1, 2, 3].map((i) => (
                  <Card key={i} className="radar-card p-4">
                    <SkeletonText lines={4} />
                  </Card>
                ))}
              </div>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
                <Card className="radar-card p-5 lg:col-span-7">
                  <Skeleton className="h-56 w-full" />
                </Card>
                <Card className="radar-card p-5 lg:col-span-5">
                  <Skeleton className="h-56 w-full" />
                </Card>
              </div>
            </div>
          )}

          {/* Error recovery state */}
          {error && !loading && (
            <Card data-fetch-error="" className="radar-card flex flex-col items-start gap-3 p-6">
              <Badge tone="danger" size="lg" className="text-[12px]">
                Lỗi tải dữ liệu
              </Badge>
              <h1 className="text-[18px] font-semibold text-foreground">
                Không thể đọc bản tin Radar
              </h1>
              <p className="text-[13.5px] text-muted-foreground">{error}</p>
              <Button
                variant="primary"
                size="md"
                icon={<RotateCcw className="size-4" />}
                onClick={() => void loadIssueData()}
              >
                Thử tải lại
              </Button>
            </Card>
          )}

          {/* Main Dashboard */}
          {payload && (
            <>
              {/* Masthead */}
              <header className="flex flex-col gap-2 border-b border-border pb-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge tone="neutral" size="lg" shape="pill" className="radar-num text-[12px]">
                      <StatusDot
                        state={payload.warnings.length === 0 ? "finished" : "blocked"}
                        pulse={false}
                        label={false}
                      />
                      Số #{String(payload.issue_number).padStart(2, "0")} · {payload.run_date_vi}
                    </Badge>
                    <Badge tone="info" variant="outline" size="lg" className="radar-num text-[12px]">
                      {payload.window_label}
                    </Badge>
                  </div>
                  <p className="radar-num font-mono text-[12px] text-muted-foreground">
                    Cập nhật UTC: {payload.generated_at}
                  </p>
                </div>

                <h1 className="text-[22px] font-semibold leading-tight tracking-tight text-foreground sm:text-[26px]">
                  Personal Tech &amp; Sentiment Radar
                </h1>

                <p className="text-[13px] leading-relaxed text-muted-foreground">
                  Theo dõi 4 niche trọng tâm (<strong className="font-medium text-foreground">Coding Agents</strong>,{" "}
                  <strong className="font-medium text-foreground">Local LLM</strong>,{" "}
                  <strong className="font-medium text-foreground">AI Labs</strong>,{" "}
                  <strong className="font-medium text-foreground">Infra &amp; Security</strong>) từ HN Algolia
                  exact-match, GitHub Trending, Hugging Face Daily Papers và hn-lab-sentiment.
                </p>
              </header>

              {/* 1. Executive KPI Strip */}
              <KpiStrip kpis={payload.kpis} />

              {/* 2. Signature Knowns UI Analytics Pair */}
              <AnalyticsPair
                entityVolumes={payload.entity_volumes}
                evalScores={payload.eval_scores}
                w4ElapsedDays={payload.w4_elapsed_days}
                runDateVi={payload.run_date_vi}
              />

              {/* 3. Interactive Sentiment & Mindshare Observatory */}
              <Observatory
                activeTab={observatoryTab}
                onTabChange={setObservatoryTab}
                labMonths={payload.lab_months}
                labSentiment={payload.lab_sentiment}
                modelDecay={payload.model_decay}
                launch45d={payload.launch_45d}
                insightNote={payload.insight_note}
                entityVolumes={payload.entity_volumes}
                comments={payload.comments}
                w4ElapsedDays={payload.w4_elapsed_days}
              />

              {/* 4. Horizon Ranked Briefing Feed */}
              <SignalFeed
                signals={payload.signals}
                filteredSignals={filteredSignals}
                nicheCounts={payload.niche_counts}
                selectedNiche={selectedNiche}
                onSelectNiche={setSelectedNiche}
                selectedProfile={selectedProfile}
                onSelectProfile={setSelectedProfile}
                sortBy={sortBy}
                onSortChange={setSortBy}
                searchQuery={searchQuery}
                onResetFilters={resetFilters}
                onInspectSignal={setInspectedSignal}
              />

              {/* 5. Methodology Disclosure */}
              <MethodologySection
                w4ElapsedDays={payload.w4_elapsed_days}
                windowLabel={payload.window_label}
                labMonths={payload.lab_months}
                warnings={payload.warnings}
              />
            </>
          )}
        </div>
      </AppShell>

      {/* Signal Inspector Sheet Drawer */}
      <SignalInspectorSheet
        signal={inspectedSignal}
        onClose={() => setInspectedSignal(null)}
      />
    </>
  );
}

export default App;
