import { Card } from "@/components/ui/knowns/card";
import type { LabMonths } from "@/types/radar";

interface MethodologySectionProps {
  w4ElapsedDays: number;
  windowLabel: string;
  labMonths: LabMonths;
  warnings: string[];
}

export function MethodologySection({
  w4ElapsedDays,
  windowLabel,
  labMonths,
  warnings,
}: MethodologySectionProps) {
  return (
    <section id="section-methodology" aria-labelledby="methodology-heading" className="flex flex-col gap-3">
      <div>
        <p className="text-[12px] font-semibold uppercase tracking-[0.06em] text-muted-foreground">
          Phương pháp luận &amp; độ tin cậy
        </p>
        <h2 id="methodology-heading" className="text-[16px] font-semibold tracking-tight text-foreground">
          Minh bạch dữ liệu, bộ lọc truy vấn &amp; trọng số chấm điểm
        </h2>
      </div>

      <Card className="radar-card p-5">
        <div className="grid grid-cols-1 gap-5 md:grid-cols-2">
          <div className="flex flex-col gap-1.5">
            <h3 className="text-[13.5px] font-semibold text-foreground">
              1. Vệ sinh truy vấn Hacker News (Exact-Match)
            </h3>
            <p className="text-[13px] leading-relaxed text-muted-foreground">
              Mọi số đếm lưu lượng comment trên HN Algolia đều đặt dấu ngoặc kép cụm từ chính xác,
              tắt sửa lỗi chính tả (<span className="font-mono text-foreground">typoTolerance=false</span>) và
              giới hạn trường tìm kiếm vào <span className="font-mono text-foreground">comment_text</span> để
              tránh nhiễu chéo tên thực thể.
            </p>
          </div>

          <div className="flex flex-col gap-1.5">
            <h3 className="text-[13.5px] font-semibold text-foreground">
              2. Cửa sổ tuần W4* chưa trọn vẹn
            </h3>
            <p className="radar-num text-[13px] leading-relaxed text-muted-foreground">
              Khung đo hiện tại là <strong className="font-medium text-foreground">{windowLabel}</strong>. Các
              tuần W1, W2, W3 đủ 7.00 ngày; riêng <strong className="font-medium text-foreground">W4*</strong> mới
              trôi qua <strong className="font-medium text-foreground">{w4ElapsedDays.toFixed(2)} ngày</strong>.
              Hệ thống không ngoại suy hay điền khống số liệu cho các ngày chưa diễn ra.
            </p>
          </div>

          <div className="flex flex-col gap-1.5">
            <h3 className="text-[13.5px] font-semibold text-foreground">
              3. Thang chấm Horizon Rubric &amp; hạn mức 4 / niche
            </h3>
            <p className="text-[13px] leading-relaxed text-muted-foreground">
              Mỗi tín hiệu được chấm 0–10 theo 4 tiêu chí thực tế: <strong className="text-foreground">Độ mới 30%</strong>,{" "}
              <strong className="text-foreground">Độ sâu kỹ thuật 25%</strong>,{" "}
              <strong className="text-foreground">Tốc độ thảo luận 25%</strong> và{" "}
              <strong className="text-foreground">Độ khớp niche 20%</strong>, phân loại nghiêm ngặt vào 4 hồ sơ
              (Policy &amp; Trust, Engine / OSS, Research, Security Advisory) và cân bằng đúng 4 tín hiệu cho mỗi niche.
            </p>
          </div>

          <div className="flex flex-col gap-1.5">
            <h3 className="text-[13.5px] font-semibold text-foreground">
              4. Tách biệt nguồn đo &amp; Fact / Inference
            </h3>
            <p className="text-[13px] leading-relaxed text-muted-foreground">
              Bảng <strong className="text-foreground">Post-Launch Model Decay (≥ 1 tháng)</strong> luôn tách
              riêng khỏi <strong className="text-foreground">cửa sổ 45 ngày đầu sau launch</strong>
              {labMonths.updated ? ` (nguồn hn-lab-sentiment cập nhật ${labMonths.updated})` : ""}. Mọi thẻ tín hiệu
              tách rõ <strong className="text-foreground">Dữ liệu</strong> xác thực khỏi{" "}
              <strong className="text-foreground">Góc nhìn</strong> suy luận.
            </p>
          </div>
        </div>

        {warnings.length > 0 && (
          <div className="mt-4 border-t border-border/80 pt-3.5">
            <p className="mb-1.5 text-[12px] font-semibold uppercase tracking-[0.05em] text-muted-foreground">
              Cảnh báo thu thập trong lần chạy này ({warnings.length})
            </p>
            <ul className="list-disc space-y-1 pl-5 text-[12.5px] text-muted-foreground">
              {warnings.map((w, idx) => (
                <li key={idx}>{w}</li>
              ))}
            </ul>
          </div>
        )}
      </Card>
    </section>
  );
}
