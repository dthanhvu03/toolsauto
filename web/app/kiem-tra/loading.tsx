// PLAN-236 (3): từ trang khác bấm Kiểm tra → khung chờ ngay trong lúc lấy giá.
export default function Loading() {
  return (
    <main aria-busy="true">
      <section className="band"><div className="wrap band-row">
        <span className="eyebrow">Kiểm tra hoàn tiền</span>
        <h1>Đang lấy giá <em>và tiền hoàn…</em></h1>
        <p>Thường mất vài giây với món mới.</p>
      </div></section>
      <div className="wrap page narrow">
        <section className="panel skel" aria-label="Đang tải">
          <div className="skel-row"><span className="skel-img" /><div><span className="skel-line w80" /><span className="skel-line w50" /><span className="skel-line w60" /></div></div>
          <span className="skel-btn" />
        </section>
      </div>
    </main>
  );
}
