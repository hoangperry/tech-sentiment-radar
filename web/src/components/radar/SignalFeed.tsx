import { ArrowUpRight, RotateCcw, SlidersHorizontal } from "lucide-react";
import { Badge, type BadgeTone } from "@/components/ui/knowns/badge";
import { Button } from "@/components/ui/knowns/button";
import { Card } from "@/components/ui/knowns/card";
import { SegmentedControl } from "@/components/ui/knowns/segmented-control";
import type { RadarNiche, RadarProfile, RadarSignal, SignalStatus } from "@/types/radar";

const NICHE_OPTIONS: { id: "all" | RadarNiche; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "agents", label: "Coding Agents" },
  { id: "local", label: "Local LLM" },
  { id: "labs", label: "AI Labs" },
  { id: "security", label: "Infra & Security" },
];

const PROFILE_OPTIONS: ("all" | RadarProfile)[] = [
  "all",
  "Policy & Trust",
  "Engine / OSS",
  "Research",
  "Security Advisory",
];

function statusBadgeTone(status: SignalStatus): BadgeTone {
  if (status === "NEW") return "success";
  if (status === "RISING") return "warning";
  return "neutral";
}

function profileBadgeTone(profile: RadarProfile): BadgeTone {
  switch (profile) {
    case "Policy & Trust":
      return "warning";
    case "Engine / OSS":
      return "info";
    case "Research":
      return "accent";
    case "Security Advisory":
      return "danger";
  }
}

interface SignalFeedProps {
  signals: RadarSignal[];
  filteredSignals: RadarSignal[];
  nicheCounts: Record<RadarNiche, number>;
  selectedNiche: "all" | RadarNiche;
  onSelectNiche: (niche: "all" | RadarNiche) => void;
  selectedProfile: "all" | RadarProfile;
  onSelectProfile: (profile: "all" | RadarProfile) => void;
  sortBy: "score" | "date";
  onSortChange: (sort: "score" | "date") => void;
  searchQuery: string;
  onResetFilters: () => void;
  onInspectSignal: (signal: RadarSignal) => void;
}

export function SignalFeed({
  signals,
  filteredSignals,
  nicheCounts,
  selectedNiche,
  onSelectNiche,
  selectedProfile,
  onSelectProfile,
  sortBy,
  onSortChange,
  searchQuery,
  onResetFilters,
  onInspectSignal,
}: SignalFeedProps) {
  const hasActiveFilter =
    selectedNiche !== "all" || selectedProfile !== "all" || searchQuery.trim().length > 0;

  return (
    <section id="section-signals" aria-labelledby="signals-heading" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
            Bảng tin Horizon Rubric
          </p>
          <h2 id="signals-heading" className="text-[16px] font-semibold tracking-tight text-foreground">
            Tín hiệu xếp hạng cân bằng 4 niche
          </h2>
        </div>
        <p
          aria-live="polite"
          data-signal-count=""
          className="radar-num text-[12.5px] font-medium text-muted-foreground"
        >
          Hiển thị <strong className="text-foreground">{filteredSignals.length}</strong> /{" "}
          {signals.length} tín hiệu
        </p>
      </div>

      {/* Filter & sort control surface */}
      <Card className="radar-card flex flex-col gap-3 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          {/* Niche filters */}
          <div role="group" aria-label="Lọc theo niche" className="flex flex-wrap items-center gap-1.5">
            {NICHE_OPTIONS.map((opt) => {
              const active = selectedNiche === opt.id;
              const count = opt.id === "all" ? signals.length : (nicheCounts[opt.id] ?? 0);
              return (
                <Button
                  key={opt.id}
                  size="sm"
                  variant={active ? "primary" : "secondary"}
                  aria-pressed={active}
                  data-niche-filter={opt.id}
                  onClick={() => onSelectNiche(opt.id)}
                  className="text-[12.5px]"
                >
                  <span>{opt.label}</span>
                  <span className="radar-num ml-1 opacity-80">({count})</span>
                </Button>
              );
            })}
          </div>

          {/* Sort segmented control */}
          <SegmentedControl
            aria-label="Sắp xếp tín hiệu"
            size="sm"
            value={sortBy}
            onValueChange={(v) => onSortChange(v === "date" ? "date" : "score")}
            options={[
              { value: "score", label: "Điểm Rubric" },
              { value: "date", label: "Mới nhất" },
            ]}
          />
        </div>

        {/* Profile filters */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/70 pt-3">
          <div role="group" aria-label="Lọc theo hồ sơ xử lý" className="flex flex-wrap items-center gap-1.5">
            <span className="mr-1 inline-flex items-center gap-1 text-[12px] font-medium text-muted-foreground">
              <SlidersHorizontal className="size-3.5" aria-hidden="true" />
              Hồ sơ:
            </span>
            {PROFILE_OPTIONS.map((prof) => {
              const active = selectedProfile === prof;
              return (
                <Button
                  key={prof}
                  size="xs"
                  variant={active ? "primary" : "ghost"}
                  aria-pressed={active}
                  data-profile-filter={prof}
                  onClick={() => onSelectProfile(prof)}
                  className="text-[12px]"
                >
                  {prof === "all" ? "Tất cả hồ sơ" : prof}
                </Button>
              );
            })}
          </div>

          {hasActiveFilter && (
            <Button
              size="xs"
              variant="secondary"
              icon={<RotateCcw className="size-3.5" />}
              onClick={onResetFilters}
              data-reset-filters=""
              className="text-[12px]"
            >
              Xóa bộ lọc
            </Button>
          )}
        </div>
      </Card>

      {/* Signal cards or empty-state recovery */}
      {filteredSignals.length === 0 ? (
        <Card data-empty-signals="" className="radar-card flex flex-col items-center gap-3 p-8 text-center">
          <p className="text-[14px] font-semibold text-foreground">
            Không có tín hiệu nào khớp bộ lọc hiện tại
          </p>
          <p className="max-w-md text-[13px] text-muted-foreground">
            Thử nới lỏng từ khóa tìm kiếm hoặc đặt lại bộ lọc niche và hồ sơ để xem lại toàn bộ{" "}
            {signals.length} tín hiệu trong kỳ này.
          </p>
          <Button
            variant="secondary"
            size="md"
            icon={<RotateCcw className="size-4" />}
            onClick={onResetFilters}
            data-empty-reset=""
          >
            Xóa bộ lọc
          </Button>
        </Card>
      ) : (
        <div className="grid grid-cols-1 gap-3 md:grid-cols-2" data-signal-grid="">
          {filteredSignals.map((sig) => (
            <Card
              key={sig.id}
              data-signal-card={sig.id}
              className="radar-card flex min-w-0 flex-col justify-between gap-3 p-4 transition-colors duration-(--kn-dur-fast) hover:border-muted-foreground/50"
            >
              <div className="flex flex-col gap-2.5">
                {/* Top metadata strip */}
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge
                      tone={statusBadgeTone(sig.status)}
                      size="lg"
                      shape="pill"
                      className="text-[12px] font-semibold"
                    >
                      {sig.status}
                    </Badge>
                    <Badge tone="neutral" size="lg" className="text-[12px]">
                      {sig.niche_label}
                    </Badge>
                    <Badge
                      tone={profileBadgeTone(sig.profile)}
                      variant="outline"
                      size="lg"
                      className="text-[12px]"
                    >
                      {sig.profile}
                    </Badge>
                  </div>
                  <span className="radar-num rounded-md bg-muted px-2 py-0.5 text-[12.5px] font-semibold text-foreground">
                    {sig.score.toFixed(1)}/10
                  </span>
                </div>

                {/* Title */}
                <h3 className="text-[15px] font-semibold leading-snug tracking-tight text-foreground">
                  <button
                    type="button"
                    onClick={() => onInspectSignal(sig)}
                    data-inspect-trigger={sig.id}
                    className="cursor-pointer text-left underline-offset-4 hover:underline focus-visible:rounded-xs focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    {sig.title}
                  </button>
                </h3>

                {/* Source, date & metric */}
                <div className="radar-num flex flex-wrap items-center gap-x-2.5 gap-y-1 text-[12px] text-muted-foreground">
                  <span>{sig.source}</span>
                  <span aria-hidden="true">·</span>
                  <span>{sig.date_label}</span>
                  <span aria-hidden="true">·</span>
                  <span className="font-medium text-foreground">{sig.metric}</span>
                </div>

                {/* Fact vs Takeaway clearly separated */}
                <div className="flex flex-col gap-2 pt-0.5 text-[13px] leading-relaxed">
                  <p className="text-foreground">
                    <strong className="font-semibold text-foreground">Dữ liệu: </strong>
                    {sig.fact}
                  </p>
                  <p className="rounded-md bg-muted/55 px-3 py-2 text-muted-foreground">
                    <strong className="font-semibold text-foreground">Góc nhìn: </strong>
                    {sig.takeaway}
                  </p>
                </div>
              </div>

              {/* Card footer actions */}
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border/70 pt-2.5">
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={() => onInspectSignal(sig)}
                  className="text-[12.5px]"
                >
                  Chi tiết Rubric
                </Button>
                <a
                  href={sig.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-[12.5px] font-medium text-foreground underline-offset-4 hover:underline"
                >
                  Nguồn gốc
                  <ArrowUpRight className="size-3.5" aria-hidden="true" />
                </a>
              </div>
            </Card>
          ))}
        </div>
      )}
    </section>
  );
}
