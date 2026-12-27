import { ArrowUpRight, MessageSquareQuote } from "lucide-react";
import { Badge, type BadgeTone } from "@/components/ui/knowns/badge";
import { Card } from "@/components/ui/knowns/card";
import { Sparkline } from "@/components/ui/knowns/chart/sparkline";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/knowns/tabs";
import type {
  CommentQuote,
  EntityVolumeRow,
  LabMonths,
  LabSentimentRow,
  Launch45dRow,
  ModelDecayRow,
  Tone,
} from "@/types/radar";

const MINUS = "\u2212";

function fmtSigned(n: number): string {
  if (n > 0) return `+${n}`;
  if (n < 0) return `${MINUS}${Math.abs(n)}`;
  return "0";
}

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

interface ObservatoryProps {
  activeTab: "labs" | "ecosystem";
  onTabChange: (tab: "labs" | "ecosystem") => void;
  labMonths: LabMonths;
  labSentiment: LabSentimentRow[];
  modelDecay: ModelDecayRow[];
  launch45d: Launch45dRow[];
  insightNote: string;
  entityVolumes: EntityVolumeRow[];
  comments: CommentQuote[];
  w4ElapsedDays: number;
}

export function Observatory({
  activeTab,
  onTabChange,
  labMonths,
  labSentiment,
  modelDecay,
  launch45d,
  insightNote,
  entityVolumes,
  comments,
  w4ElapsedDays,
}: ObservatoryProps) {
  const maxAbs = Math.max(
    40,
    ...labSentiment.flatMap((r) => [Math.abs(r.prev), Math.abs(r.curr)]),
  );
  const scaleBound = Math.ceil(maxAbs / 10) * 10;

  const ecoVolumes = entityVolumes.filter((v) => v.group === "agents" || v.group === "local");

  return (
    <section
      id="section-observatory"
      aria-labelledby="observatory-heading"
      className="flex flex-col gap-3"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="text-[12px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
            Đài quan sát cảm xúc &amp; thị phần thảo luận
          </p>
          <h2 id="observatory-heading" className="text-[16px] font-semibold tracking-tight text-foreground">
            Tách biệt niềm tin hãng, độ bền model &amp; tốc độ công cụ
          </h2>
        </div>
        <p className="text-[12px] text-muted-foreground">
          Dùng phím <span className="font-mono">← / →</span> để chuyển tab.
        </p>
      </div>

      <Card className="radar-card p-4 sm:p-5">
        <Tabs
          value={activeTab}
          onValueChange={(v) => onTabChange(v === "ecosystem" ? "ecosystem" : "labs")}
          variant="underline"
        >
          <TabsList aria-label="Đài quan sát cảm xúc và hệ sinh thái" flush>
            <TabsTrigger value="labs" badge={labSentiment.length} className="px-2 min-[480px]:px-3">
              <span className="min-[480px]:hidden">AI Labs &amp; Decay</span>
              <span className="hidden min-[480px]:inline">AI Labs &amp; Model Decay</span>
            </TabsTrigger>
            <TabsTrigger value="ecosystem" badge={ecoVolumes.length} className="px-2 min-[480px]:px-3">
              <span className="min-[480px]:hidden">Agents &amp; Local</span>
              <span className="hidden min-[480px]:inline">Coding Agents &amp; Local Engines</span>
            </TabsTrigger>
          </TabsList>

          {/* TAB 1: AI Labs & Model Decay */}
          <TabsContent value="labs" className="pt-4">
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-12">
              {/* Diverging horizontal bar chart */}
              <div className="flex min-w-0 flex-col gap-3 xl:col-span-6">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-[14px] font-semibold text-foreground">
                    Net Sentiment các AI Lab ({labMonths.prev_label} → {labMonths.curr_full})
                  </h3>
                  <div className="flex items-center gap-3 text-[12px] text-muted-foreground">
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        aria-hidden="true"
                        className="inline-block size-2.5 rounded-full border-2 border-foreground/70 bg-card"
                      />
                      {labMonths.prev_label}
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        aria-hidden="true"
                        className="inline-block h-2.5 w-4 rounded-xs"
                        style={{ backgroundColor: "var(--radar-pos)" }}
                      />
                      {labMonths.curr_label} (+)
                    </span>
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        aria-hidden="true"
                        className="inline-block h-2.5 w-4 rounded-xs"
                        style={{ backgroundColor: "var(--radar-neg)" }}
                      />
                      {labMonths.curr_label} ({MINUS})
                    </span>
                  </div>
                </div>

                {labSentiment.length === 0 ? (
                  <p className="rounded-lg bg-muted/60 p-4 text-[13px] text-muted-foreground">
                    Nguồn hn-lab-sentiment tạm trống trong lần chạy này.
                  </p>
                ) : (
                  <div className="flex flex-col gap-2" data-diverging-chart="">
                    {/* Header axis using exact same radar-div-grid column track */}
                    <div className="radar-div-grid border-b border-border/80 pb-1.5 text-[12px] text-muted-foreground">
                      <span>AI Lab</span>
                      <div className="relative h-5">
                        <span className="radar-num absolute left-0 top-0">{fmtSigned(-scaleBound)}</span>
                        <span
                          data-diverging-axis-zero=""
                          className="radar-num absolute left-1/2 top-0 -translate-x-1/2 font-semibold text-foreground"
                        >
                          0
                        </span>
                        <span className="radar-num absolute right-0 top-0">{fmtSigned(scaleBound)}</span>
                      </div>
                      <span className="text-right">Δ tháng</span>
                    </div>

                    {labSentiment.map((row) => {
                      const currPct = Math.min(50, (Math.abs(row.curr) / scaleBound) * 50);
                      const prevLeftPct = 50 + (row.prev / scaleBound) * 50;
                      const clampedPrev = Math.max(2, Math.min(98, prevLeftPct));
                      const barLeft = row.curr >= 0 ? 50 : 50 - currPct;
                      const barColor =
                        row.curr > 0
                          ? "var(--radar-pos)"
                          : row.curr < 0
                            ? "var(--radar-neg)"
                            : "var(--muted-foreground)";

                      return (
                        <div
                          key={row.name}
                          className="radar-div-grid py-1"
                          data-diverging-row={row.name}
                        >
                          <div className="min-w-0">
                            <p className="truncate text-[13px] font-medium text-foreground">
                              {row.name}
                            </p>
                            <p className="radar-num truncate text-[12px] text-muted-foreground">
                              {fmtSigned(row.prev)} → <strong className="font-semibold text-foreground">{fmtSigned(row.curr)}</strong>
                            </p>
                          </div>

                          <div
                            className="relative h-6 rounded-sm bg-muted/65"
                            role="img"
                            aria-label={`${row.name}: ${labMonths.prev_label} ${fmtSigned(row.prev)}, ${labMonths.curr_label} ${fmtSigned(row.curr)}`}
                          >
                            {/* Exact 0-axis hairline centered at 50% */}
                            <span
                              aria-hidden="true"
                              data-diverging-row-zero=""
                              className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-border"
                            />
                            {/* Current month filled diverging bar */}
                            <span
                              aria-hidden="true"
                              className="absolute top-1.5 bottom-1.5 rounded-[2px]"
                              style={{
                                left: `${barLeft}%`,
                                width: `${Math.max(1.5, currPct)}%`,
                                backgroundColor: barColor,
                              }}
                            />
                            {/* Previous month hollow ring marker */}
                            <span
                              aria-hidden="true"
                              title={`${labMonths.prev_label}: ${fmtSigned(row.prev)}`}
                              className="absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full border-2 border-foreground bg-card"
                              style={{ left: `${clampedPrev}%` }}
                            />
                          </div>

                          <div className="flex justify-end">
                            <Badge
                              tone={row.delta > 0 ? "success" : row.delta < 0 ? "danger" : "neutral"}
                              size="lg"
                              className="radar-num text-[12px]"
                            >
                              {fmtSigned(row.delta)}
                            </Badge>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                <div className="rounded-lg bg-muted/55 px-3.5 py-2.5 text-[12.5px] leading-relaxed text-muted-foreground">
                  <strong className="font-semibold text-foreground">Lưu ý diễn giải: </strong>
                  {insightNote}
                </div>
              </div>

              {/* Post-Launch Model Decay (>= 1 month) + Separate 45-day launch window */}
              <div className="flex min-w-0 flex-col gap-4 xl:col-span-6">
                <div className="flex flex-col gap-2">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h3 className="text-[14px] font-semibold text-foreground">
                      Post-Launch Model Decay (≥ 1 tháng sau ra mắt)
                    </h3>
                    <span className="text-[12px] text-muted-foreground">
                      Đo độ bền sentiment thực tế
                    </span>
                  </div>

                  {modelDecay.length === 0 ? (
                    <p className="rounded-lg bg-muted/60 p-3 text-[13px] text-muted-foreground">
                      Chưa có bảng Post-Launch Decay trong lần chạy này.
                    </p>
                  ) : (
                    <>
                      <p
                        data-table-scroll-hint="decay"
                        className="text-[12px] text-muted-foreground sm:hidden"
                      >
                        ← Vuốt ngang xem đủ cột →
                      </p>
                      <div className="overflow-x-auto">
                        <table className="w-full min-w-[440px] border-collapse text-left text-[13px]">
                        <thead>
                          <tr className="border-b border-border text-[12px] font-medium text-muted-foreground">
                            <th className="py-2 pr-3 font-medium">Model</th>
                            <th className="py-2 px-2 text-right font-medium">Launch</th>
                            <th className="py-2 px-2 text-right font-medium">Mới nhất</th>
                            <th className="py-2 px-2 text-right font-medium">Biến động</th>
                            <th className="py-2 pl-2 text-right font-medium">Lượt chấm</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-border/70">
                          {modelDecay.map((row) => (
                            <tr key={row.model} className="hover:bg-muted/40">
                              <td className="py-2 pr-3 font-medium text-foreground">
                                <span className="block truncate">{row.model}</span>
                                {row.note && (
                                  <span className="radar-num block text-[12px] font-normal text-muted-foreground">
                                    {row.note}
                                  </span>
                                )}
                              </td>
                              <td className="radar-num py-2 px-2 text-right text-muted-foreground">
                                {fmtSigned(row.launch)}
                              </td>
                              <td className="radar-num py-2 px-2 text-right font-semibold text-foreground">
                                {fmtSigned(row.latest)}
                              </td>
                              <td className="py-2 px-2 text-right">
                                <Badge
                                  tone={row.delta >= 0 ? "success" : "danger"}
                                  size="lg"
                                  className="radar-num text-[12px]"
                                >
                                  {fmtSigned(row.delta)}
                                </Badge>
                              </td>
                              <td className="radar-num py-2 pl-2 text-right text-muted-foreground">
                                {row.ratings.toLocaleString("en-US")}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      </div>
                    </>
                  )}
                </div>

                {/* Strictly separated 45-day launch window block */}
                {launch45d.length > 0 && (
                  <div
                    data-launch-45d-block=""
                    className="flex flex-col gap-2 rounded-lg bg-muted/45 p-3.5"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h4 className="text-[13px] font-semibold text-foreground">
                        Cửa sổ 45 ngày đầu sau launch (tách riêng khỏi Model Decay)
                      </h4>
                      <Badge tone="warning" size="lg" className="text-[12px]">
                        Chưa đủ mốc ≥ 1 tháng
                      </Badge>
                    </div>
                    <div className="flex flex-col gap-1.5">
                      {launch45d.map((item) => (
                        <div
                          key={item.model}
                          className="flex flex-wrap items-center justify-between gap-2 border-t border-border/60 pt-1.5 first:border-t-0 first:pt-0 text-[12.5px]"
                        >
                          <div className="min-w-0">
                            <span className="font-medium text-foreground">{item.model}</span>
                            {item.release_date && (
                              <span className="radar-num ml-2 text-[12px] text-muted-foreground">
                                ({item.release_date})
                              </span>
                            )}
                          </div>
                          <div className="radar-num flex flex-wrap items-center gap-2">
                            <span className="font-semibold text-foreground">
                              Net {fmtSigned(item.net)}
                            </span>
                            {item.pos_pct !== null && item.neg_pct !== null && (
                              <span className="text-[12px] text-muted-foreground">
                                {item.pos_pct}%+ / {item.neg_pct}%{MINUS}
                              </span>
                            )}
                            <span className="text-[12px] text-muted-foreground">
                              · {item.ratings.toLocaleString("en-US")} lượt
                            </span>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          </TabsContent>

          {/* TAB 2: Coding Agents & Local Engines */}
          <TabsContent value="ecosystem" className="pt-4">
            <div className="flex flex-col gap-6">
              {/* Exact-match W1–W4 volume table */}
              <div className="flex flex-col gap-2">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="text-[14px] font-semibold text-foreground">
                    Lưu lượng comment HN chính xác (Exact-match W1–W4*)
                  </h3>
                  <span className="radar-num text-[12px] text-muted-foreground">
                    W4* = {w4ElapsedDays.toFixed(2)} ngày · <span className="font-mono">typoTolerance=false</span>
                  </span>
                </div>

                {ecoVolumes.length === 0 ? (
                  <p className="rounded-lg bg-muted/60 p-4 text-[13px] text-muted-foreground">
                    Chưa có dữ liệu lưu lượng comment HN trong lần chạy này.
                  </p>
                ) : (
                  <>
                    <p
                      data-table-scroll-hint="volume"
                      className="text-[12px] text-muted-foreground sm:hidden"
                    >
                      ← Vuốt ngang xem đủ cột →
                    </p>
                    <div className="overflow-x-auto">
                      <table className="w-full min-w-[600px] border-collapse text-left text-[13px]">
                      <thead>
                        <tr className="border-b border-border text-[12px] font-medium text-muted-foreground">
                          <th className="py-2 pr-3 font-medium">Nhóm</th>
                          <th className="py-2 px-2 font-medium">Thực thể</th>
                          <th className="py-2 px-2 text-right font-medium">W1</th>
                          <th className="py-2 px-2 text-right font-medium">W2</th>
                          <th className="py-2 px-2 text-right font-medium">W3</th>
                          <th className="py-2 px-2 text-right font-medium">W4*</th>
                          <th className="py-2 px-2 text-right font-medium">Tổng</th>
                          <th className="py-2 px-2 text-right font-medium">Nửa sau</th>
                          <th className="py-2 pl-2 text-right font-medium">Xu hướng</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border/70">
                        {ecoVolumes.map((row) => (
                          <tr key={`${row.group}-${row.entity}`} className="hover:bg-muted/40">
                            <td className="py-2 pr-3">
                              <Badge
                                tone={row.group === "agents" ? "info" : "neutral"}
                                size="lg"
                                className="text-[12px]"
                              >
                                {row.group === "agents" ? "Agent" : "Local"}
                              </Badge>
                            </td>
                            <td className="py-2 px-2 font-medium text-foreground">{row.entity}</td>
                            <td className="radar-num py-2 px-2 text-right text-muted-foreground">
                              {(row.w[0] ?? 0).toLocaleString("en-US")}
                            </td>
                            <td className="radar-num py-2 px-2 text-right text-muted-foreground">
                              {(row.w[1] ?? 0).toLocaleString("en-US")}
                            </td>
                            <td className="radar-num py-2 px-2 text-right text-muted-foreground">
                              {(row.w[2] ?? 0).toLocaleString("en-US")}
                            </td>
                            <td className="radar-num py-2 px-2 text-right text-muted-foreground">
                              {(row.w[3] ?? 0).toLocaleString("en-US")}
                            </td>
                            <td className="radar-num py-2 px-2 text-right font-semibold text-foreground">
                              {row.total.toLocaleString("en-US")}
                            </td>
                            <td className="py-2 px-2 text-right">
                              <Badge tone={toneToBadge(row.tone)} size="lg" className="radar-num text-[12px]">
                                {row.pct}
                              </Badge>
                            </td>
                            <td className="py-2 pl-2">
                              <div className="flex justify-end">
                                <Sparkline
                                  values={row.w}
                                  label={`${row.entity} W1 đến W4*`}
                                  color={
                                    row.tone === "pos"
                                      ? "var(--radar-pos)"
                                      : row.tone === "neg"
                                        ? "var(--radar-neg)"
                                        : "var(--chart-1)"
                                  }
                                  smooth
                                  width={84}
                                  height={24}
                                />
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                    </div>
                  </>
                )}
              </div>

              {/* Verbatim HN comment evidence */}
              <div className="flex flex-col gap-3">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <h3 className="inline-flex items-center gap-1.5 text-[14px] font-semibold text-foreground">
                    <MessageSquareQuote className="size-4 text-muted-foreground" />
                    Trích dẫn nguyên văn từ Hacker News
                  </h3>
                  <span className="text-[12px] text-muted-foreground">
                    Mọi trích dẫn đều có permalink gốc kiểm chứng
                  </span>
                </div>

                {comments.length === 0 ? (
                  <p className="rounded-lg bg-muted/60 p-4 text-[13px] text-muted-foreground">
                    Chưa có trích dẫn comment HN mới trong cửa sổ gần nhất.
                  </p>
                ) : (
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    {comments.map((q) => (
                      <article
                        key={q.id}
                        className="flex flex-col justify-between gap-2.5 rounded-lg bg-muted/45 p-3.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <Badge tone={toneToBadge(q.tone)} size="lg" className="text-[12px]">
                            {q.tag}
                          </Badge>
                          <span className="radar-num text-[12px] text-muted-foreground">
                            {q.author} · {q.date}
                          </span>
                        </div>
                        <p className="text-[13px] leading-relaxed text-foreground">{q.text}</p>
                        <div className="flex items-center justify-end">
                          <a
                            href={q.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1 text-[12px] font-medium text-foreground underline-offset-4 hover:underline"
                          >
                            Mở bình luận HN #{q.id}
                            <ArrowUpRight className="size-3.5" />
                          </a>
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </TabsContent>
        </Tabs>
      </Card>
    </section>
  );
}
