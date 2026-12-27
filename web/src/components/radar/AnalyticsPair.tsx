import { useMemo, useState } from "react";
import { Activity } from "lucide-react";
import { AreaTrendCard, type AreaTrendPeriod } from "@/components/ui/knowns/blocks/analytics/area-trend-card";
import { EvalScore, type EvalRating, type EvalRun } from "@/components/ui/knowns/blocks/analytics/eval-score";
import type { EntityVolumeRow, EvalScoresPayload, RadarNiche } from "@/types/radar";

const GROUP_PERIODS: AreaTrendPeriod[] = [
  { id: "labs", label: "AI Labs" },
  { id: "agents", label: "Coding Agents" },
  { id: "local", label: "Local Engines" },
];

const SERIES_PALETTE = [
  "var(--chart-1)",
  "var(--chart-3)",
  "var(--chart-4)",
  "var(--chart-5)",
  "var(--radar-info)",
];

const RUBRIC_RATINGS: EvalRating[] = [
  { min: 85, label: "Rất mạnh" },
  { min: 75, label: "Tốt" },
  { min: 60, label: "Khá" },
  { min: 0, label: "Theo dõi" },
];

const NICHE_ORDER: RadarNiche[] = ["agents", "local", "labs", "security"];

const CRITERION_NOTES: Record<string, string> = {
  novelty: "Mới ra mắt & tính thời sự",
  technical_depth: "Kiến trúc, benchmark & mã nguồn",
  community_velocity: "Tốc độ điểm, comment & stars",
  niche_fit: "Độ sát với 4 niche ưu tiên",
};

interface AnalyticsPairProps {
  entityVolumes: EntityVolumeRow[];
  evalScores: EvalScoresPayload;
  w4ElapsedDays: number;
  runDateVi: string;
}

export function AnalyticsPair({
  entityVolumes,
  evalScores,
  w4ElapsedDays,
  runDateVi,
}: AnalyticsPairProps) {
  const [groupId, setGroupId] = useState<string>("labs");

  const { chartData, series, halfDelta } = useMemo(() => {
    const groupRows = entityVolumes
      .filter((r) => r.group === groupId)
      .sort((a, b) => b.total - a.total)
      .slice(0, 4);

    const labels = ["W1", "W2", "W3", "W4*"];
    const data = labels.map((lbl, idx) => {
      const row: Record<string, string | number> = { week: lbl };
      for (const item of groupRows) {
        row[item.entity] = Number(item.w[idx] ?? 0);
      }
      return row;
    });

    const firstHalf = groupRows.reduce((acc, r) => acc + (r.w[0] ?? 0) + (r.w[1] ?? 0), 0);
    const secondHalf = groupRows.reduce((acc, r) => acc + (r.w[2] ?? 0) + (r.w[3] ?? 0), 0);
    const delta = firstHalf > 0 ? (secondHalf - firstHalf) / firstHalf : 0;

    return {
      chartData: data,
      series: groupRows.map((item, idx) => ({
        key: item.entity,
        label: item.entity,
        color: SERIES_PALETTE[idx % SERIES_PALETTE.length],
      })),
      halfDelta: delta,
    };
  }, [entityVolumes, groupId]);

  const evalRuns: EvalRun[] = useMemo(() => {
    const toRun = (bucket: EvalScoresPayload["overall"], dateText: string): EvalRun => ({
      label: bucket.id === "all" ? "Toàn bộ" : bucket.label,
      date: `${bucket.count} tín hiệu`,
      criteria: bucket.criteria.map((c) => {
        const maxPts = Math.round(c.weight * 100);
        const earned = Math.round(c.score * c.weight * 10) / 10;
        return {
          label: `${c.label} (${maxPts}%)`,
          note: CRITERION_NOTES[c.key] ?? `Điểm trung bình ${c.score.toFixed(1)}/100`,
          score: earned,
          max: maxPts,
        };
      }),
    });

    const allRun = toRun(evalScores.overall, runDateVi);
    const nicheRuns = NICHE_ORDER.map((n) => toRun(evalScores.by_niche[n], runDateVi));
    return [allRun, ...nicheRuns];
  }, [evalScores, runDateVi]);

  return (
    <section aria-labelledby="analytics-heading" className="flex flex-col gap-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
            Phân tích chuyên sâu
          </p>
          <h2 id="analytics-heading" className="text-[16px] font-semibold tracking-tight text-foreground">
            Lưu lượng HN 4 tuần &amp; điểm Rubric Horizon
          </h2>
        </div>
        <p className="radar-num text-[12px] text-muted-foreground">
          Chuẩn hóa exact-match <span className="font-mono">typoTolerance=false</span> · W4* = {w4ElapsedDays.toFixed(2)} ngày
        </p>
      </div>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
        <div className="flex min-w-0 flex-col lg:col-span-7" data-analytics-card="area-trend">
          <AreaTrendCard
            title="Lưu lượng thảo luận HN 4 tuần"
            icon={<Activity className="size-4" />}
            data={chartData}
            x="week"
            series={series}
            mode="stacked"
            curve="smooth"
            periods={GROUP_PERIODS}
            period={groupId}
            onPeriodChange={setGroupId}
            delta={halfDelta}
            unit="comments"
            height={220}
            chartLabel="Biểu đồ diện tích số lượng comment HN theo tuần W1 đến W4*"
            allSeriesLabel="Tất cả chuỗi"
            ofTotalLabel="tổng số"
            className="radar-analytics-card flex-1"
          />
          <p className="radar-num mt-2 px-1 text-[12px] text-muted-foreground">
            * Lưu ý: Cửa sổ <strong className="font-medium text-foreground">W4*</strong> mới trôi qua{" "}
            <strong className="font-medium text-foreground">{w4ElapsedDays.toFixed(2)} ngày</strong> (chưa đủ 7 ngày như W1–W3); tỷ lệ % phản ánh tổng nửa sau (W3+W4*) so với nửa đầu (W1+W2).
          </p>
        </div>

        <div className="flex min-w-0 flex-col lg:col-span-5" data-analytics-card="eval-score">
          <EvalScore
            title="Điểm chất lượng Horizon Rubric"
            description="Trung bình có trọng số (0–100) theo 4 tiêu chí chấm tín hiệu thực tế."
            runs={evalRuns}
            defaultRun={0}
            ratings={RUBRIC_RATINGS}
            shape="arc"
            size={280}
            outOfLabel="/ 100 điểm"
            className="radar-card flex-1"
          />
        </div>
      </div>
    </section>
  );
}
