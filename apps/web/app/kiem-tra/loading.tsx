// PLAN-236 (3): từ trang khác bấm Kiểm tra → khung chờ ngay trong lúc lấy giá (cùng bố cục trang kết quả, PLAN-239).
import { CheckSkeleton } from "@/components/CheckSkeleton";

export default function Loading() {
  return (
    <main className="wrap page narrow check-page" aria-busy="true">
      <h1 className="check-title">Kiểm tra hoàn tiền</h1>
      <CheckSkeleton />
    </main>
  );
}
