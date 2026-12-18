// Khung chờ kết quả Kiểm tra hoàn tiền (PLAN-239): hiện ngay, trong lúc lấy giá món mới (0,5–2 giây).
export function CheckSkeleton() {
  return (
    <section className="panel check-card skel" aria-label="Đang lấy giá">
      <div className="skel-row"><span className="skel-img" /><div><span className="skel-line w80" /><span className="skel-line w50" /><span className="skel-line w60" /></div></div>
      <span className="skel-btn" />
      <p className="check-wait"><i className="spin" aria-hidden="true" />Đang lấy giá và tiền hoàn từ Shopee…</p>
    </section>
  );
}
