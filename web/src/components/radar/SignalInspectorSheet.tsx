import { ArrowUpRight, MessageSquare } from "lucide-react";
import { Badge, type BadgeTone } from "@/components/ui/knowns/badge";
import { Button } from "@/components/ui/knowns/button";
import { Progress, type ProgressTone } from "@/components/ui/knowns/progress";
import { Separator } from "@/components/ui/knowns/separator";
import { Sheet } from "@/components/ui/knowns/sheet";
import type { RadarSignal, SignalStatus } from "@/types/radar";

function statusTone(status: SignalStatus): BadgeTone {
  if (status === "NEW") return "success";
  if (status === "RISING") return "warning";
  return "neutral";
}

interface SignalInspectorSheetProps {
  signal: RadarSignal | null;
  onClose: () => void;
}

export function SignalInspectorSheet({ signal, onClose }: SignalInspectorSheetProps) {
  const criteria: { label: string; weight: string; value: number; tone: ProgressTone }[] = signal
    ? [
        { label: "Độ mới (Novelty)", weight: "30%", value: signal.novelty, tone: "info" },
        { label: "Độ sâu kỹ thuật (Technical Depth)", weight: "25%", value: signal.technical_depth, tone: "success" },
        { label: "Tốc độ thảo luận (Community Velocity)", weight: "25%", value: signal.community_velocity, tone: "warning" },
        { label: "Độ khớp niche (Niche Fit)", weight: "20%", value: signal.niche_fit, tone: "accent" },
      ]
    : [];

  return (
    <Sheet
      open={signal !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      side="right"
      size="lg"
      title={signal?.title ?? "Chi tiết tín hiệu"}
      description={
        signal ? `${signal.niche_label} · ${signal.profile} · ${signal.date_label}` : undefined
      }
      footer={
        <div className="flex w-full flex-wrap items-center justify-between gap-2">
          {signal ? (
            <a
              href={signal.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-[13px] font-medium text-foreground underline-offset-4 hover:underline"
            >
              Mở liên kết nguồn
              <ArrowUpRight className="size-4" aria-hidden="true" />
            </a>
          ) : (
            <span />
          )}
          <Button variant="secondary" size="sm" onClick={onClose}>
            Đóng (Esc)
          </Button>
        </div>
      }
    >
      {signal && (
        <div className="flex flex-col gap-5" data-inspector-content="">
          {/* Summary header badges & score */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge tone={statusTone(signal.status)} size="lg" shape="pill" className="text-[12px]">
                {signal.status}
              </Badge>
              <Badge tone="neutral" size="lg" className="text-[12px]">
                {signal.niche_label}
              </Badge>
              <Badge tone="info" variant="outline" size="lg" className="text-[12px]">
                {signal.profile}
              </Badge>
            </div>
            <div className="radar-num rounded-lg bg-muted px-3 py-1 text-[16px] font-semibold text-foreground">
              {signal.score.toFixed(1)} <span className="text-[12.5px] font-normal text-muted-foreground">/ 10</span>
            </div>
          </div>

          <Separator />

          {/* 4 Horizon Rubric Progress bars */}
          <div className="flex flex-col gap-3">
            <h3 className="text-[13.5px] font-semibold text-foreground">
              Phân rã 4 tiêu chí Horizon Rubric
            </h3>
            <div className="flex flex-col gap-3">
              {criteria.map((c) => (
                <Progress
                  key={c.label}
                  label={
                    <span className="flex items-center justify-between gap-2 text-[12.5px]">
                      <span>{c.label}</span>
                      <span className="text-[12px] text-muted-foreground">Trọng số {c.weight}</span>
                    </span>
                  }
                  value={c.value}
                  max={10}
                  tone={c.tone}
                  size="md"
                  valueLabel="top"
                  format={(v) => `${v.toFixed(1)} / 10`}
                />
              ))}
            </div>
          </div>

          <Separator />

          {/* Fact & Takeaway */}
          <div className="flex flex-col gap-3 text-[13.5px] leading-relaxed">
            <div>
              <p className="mb-1 text-[12px] font-semibold uppercase tracking-[0.05em] text-muted-foreground">
                Dữ liệu xác thực (Fact)
              </p>
              <p className="text-foreground">{signal.fact}</p>
            </div>
            <div className="rounded-lg bg-muted/60 p-3.5">
              <p className="mb-1 text-[12px] font-semibold uppercase tracking-[0.05em] text-muted-foreground">
                Góc nhìn &amp; khuyến nghị (Inference)
              </p>
              <p className="text-foreground">{signal.takeaway}</p>
            </div>
          </div>

          <Separator />

          {/* Metadata & external links */}
          <dl className="grid grid-cols-1 gap-2.5 text-[13px] sm:grid-cols-2">
            <div>
              <dt className="text-[12px] text-muted-foreground">Nguồn thu thập</dt>
              <dd className="font-medium text-foreground">{signal.source}</dd>
            </div>
            <div>
              <dt className="text-[12px] text-muted-foreground">Chỉ số ghi nhận</dt>
              <dd className="radar-num font-medium text-foreground">{signal.metric}</dd>
            </div>
            <div>
              <dt className="text-[12px] text-muted-foreground">Ngày công bố</dt>
              <dd className="radar-num font-medium text-foreground">{signal.date}</dd>
            </div>
            <div>
              <dt className="text-[12px] text-muted-foreground">Thứ hạng trong kỳ</dt>
              <dd className="radar-num font-medium text-foreground">#{signal.rank}</dd>
            </div>
          </dl>

          {signal.hn_url && signal.hn_url !== signal.url && (
            <a
              href={signal.hn_url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 rounded-lg bg-muted/60 px-3.5 py-2.5 text-[13px] font-medium text-foreground transition-colors hover:bg-muted"
            >
              <MessageSquare className="size-4 text-muted-foreground" aria-hidden="true" />
              <span>Xem chuỗi thảo luận trên Hacker News</span>
              <ArrowUpRight className="ml-auto size-4" aria-hidden="true" />
            </a>
          )}
        </div>
      )}
    </Sheet>
  );
}
