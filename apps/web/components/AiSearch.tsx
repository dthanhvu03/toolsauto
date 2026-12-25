import { Icon } from "./Icon";

/** Ô tìm món AI Store. Form GET nên chạy cả khi chưa có JavaScript; `keep`: tham số giữ lại trên địa chỉ (UTM). */
export function AiSearch({ q = "", keep = [] }: { q?: string; keep?: [string, string][] }) {
  return (
    <form className="paste light ai-find" action="/ai-store" role="search">
      <label><Icon name="search" size={20} /><span className="sr">Tìm món AI Store</span>
        <input type="search" name="q" defaultValue={q} key={q} placeholder="Tìm ChatGPT, Canva, VPN…" autoComplete="off" maxLength={80} enterKeyHint="search" /></label>
      {keep.map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
      <button type="submit">Tìm</button>
    </form>
  );
}
