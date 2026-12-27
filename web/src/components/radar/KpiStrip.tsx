import { Badge, type BadgeTone } from "@/components/ui/knowns/badge";
import { Card } from "@/components/ui/knowns/card";
import { Sparkline } from "@/components/ui/knowns/chart/sparkline";
import type { RadarKpi, Tone } from "@/types/radar";

function toneToBadge(tone: Tone): BadgeTone {
  switch (tone) {
    case "pos":
      return "success";
    case "neg":
      return "danger";
    case "warn":
      return "warning";
    default:
      return "info";
  }
}

function toneColor(tone: Tone): string {
  switch (tone) {
    case "pos":
      return "var(--radar-pos)";
    case "neg":
      return "var(--radar-neg)";
    case "warn":
      return "var(--radar-warn)";
    default:
      return "var(--radar-info)";
  }
}

export function KpiStrip({ kpis }: { kpis: RadarKpi[] }) {
  return (
    <section aria-labelledby="kpi-strip-heading" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
            Chỉ số điều hành
          </p>
          <h2 id="kpi-strip-heading" className="text-[16px] font-semibold tracking-tight text-foreground">
            Nhịp cảm xúc &amp; động lượng chính
          </h2>
        </div>
        <p className="text-[12px] text-muted-foreground">
          Mỗi sparkline ghi rõ chuỗi đo thực tế — không nội suy điểm trung gian.
        </p>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => {
          const stroke = toneColor(kpi.tone);
          return (
            <Card
              key={kpi.id}
              data-kpi-card={kpi.id}
              className="radar-card flex min-w-0 flex-col gap-3 p-4"
            >
              {/* Fixed-height header keeps hero values horizontally aligned across desktop columns */}
              <div className="flex min-h-[42px] flex-col justify-start gap-0.5">
                <p className="truncate text-[13px] font-semibold leading-snug text-foreground">
                  {kpi.label}
                </p>
                <p className="truncate text-[12px] leading-snug text-muted-foreground">
                  {kpi.sub}
                </p>
              </div>

              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <span
                  data-kpi-hero=""
                  className="radar-num text-[28px] font-semibold leading-none tracking-tight text-foreground"
                >
                  {kpi.value}
                </span>
                <Badge
                  tone={toneToBadge(kpi.tone)}
                  size="lg"
                  shape="pill"
                  className="radar-num text-[12px]"
                >
                  {kpi.delta}
                </Badge>
              </div>

              <div className="mt-auto flex flex-col gap-1.5 pt-1">
                <p
                  data-kpi-spark-label=""
                  className="kpi-spark-label text-[12px] leading-snug font-medium text-muted-foreground"
                >
                  {kpi.chartLabel}
                </p>

                {kpi.bars && kpi.bars.length > 0 ? (
                  <div className="flex min-h-[38px] flex-col justify-center gap-1.5" role="img" aria-label={kpi.chartLabel}>
                    {kpi.bars.map((bar) => {
                      const pct = bar.max > 0 ? Math.max(8, Math.round((bar.val / bar.max) * 100)) : 0;
                      return (
                        <div key={bar.name} className="grid grid-cols-[78px_minmax(0,1fr)_48px] items-center gap-2 text-[12px]">
                          <span className="truncate text-muted-foreground">{bar.name}</span>
                          <div className="h-2 overflow-hidden rounded-full bg-muted">
                            <div
                              className="h-full rounded-full"
                              style={{ width: `${pct}%`, backgroundColor: stroke }}
                            />
                          </div>
                          <span className="radar-num text-right font-medium text-foreground">
                            {bar.label}
                          </span>
                        </div>
                      );
                    })}
                  </div>
                ) : kpi.series && kpi.series.length > 0 ? (
                  <div className="flex h-[38px] items-center">
                    <Sparkline
                      values={kpi.series}
                      label={`${kpi.label} — ${kpi.chartLabel}`}
                      color={stroke}
                      area
                      smooth
                      fluid
                      baseline
                      height={34}
                    />
                  </div>
                ) : (
                  <div className="flex h-[38px] items-center text-[12px] text-muted-foreground">
                    Không có chuỗi so sánh kỳ này
                  </div>
                )}

                <p
                  data-kpi-foot=""
                  className="radar-num border-t border-border/70 pt-2 text-[12px] leading-snug text-muted-foreground [overflow-wrap:anywhere] xl:min-h-[42px]"
                >
                  {kpi.foot}
                </p>
              </div>
            </Card>
          );
        })}
      </div>
    </section>
  );
}
