"use client";
// Lưới món của trang gu: cuộn gần tới cuối thì tải trang kế (TanStack Query + react-intersection-observer).
// Trang đầu do máy chủ dựng sẵn; link «Xem thêm» vẫn là link thật cho Google và khi chưa có JavaScript.
import { QueryClient, QueryClientProvider, useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useInView } from "react-intersection-observer";
import { compact, vnd } from "@/lib/format";
import type { GuCard, GuPage } from "@/lib/gu";
import { BuyLink } from "./CashbackLink";
import { Icon } from "./Icon";

const AUTO = 4; // tự tải 4 trang liền rồi chờ khách bấm, để vẫn xuống được chân trang

function Card({ i, eager }: { i: GuCard; eager: boolean }) {
  const buy = { cash: i.cash, link: i.link, direct: i.direct, item: i };
  return (
    <article className="card">
      <div className="pic"><BuyLink {...buy} hidden>
        {i.thumb ? <img src={i.thumb} alt="" loading={eager ? "eager" : "lazy"} width={300} height={300} referrerPolicy="no-referrer" /> : null}</BuyLink></div>
      <div className="body">
        <h3 title={i.name}>{i.name}</h3>
        <div className="prices"><strong>{vnd(i.price)}</strong>{i.usual > i.price ? <s>{vnd(i.usual)}</s> : null}</div>
        <p className="meta">{i.rating ? <><Icon name="star" size={13} className="star" />{i.rating.toFixed(1).replace(".", ",")} · </> : null}Bán {compact(i.sold)}</p>
        <BuyLink {...buy} className="btn main">{buy.cash ? "Mua có hoàn tiền" : "Mua trên sàn"}</BuyLink>
      </div>
    </article>
  );
}

type Props = { first: GuPage; query: string; more: string };

function Grid({ first, query, more }: Props) {
  const { data, fetchNextPage, hasNextPage, isFetchingNextPage, isError } = useInfiniteQuery({
    queryKey: ["gu", query, first.page],
    queryFn: async ({ pageParam, signal }): Promise<GuPage> => {
      const res = await fetch(`/danh-muc/gu/mon?${query}&trang=${pageParam}`, { signal });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return res.json();
    },
    initialPageParam: first.page,
    initialData: { pages: [first], pageParams: [first.page] },
    getNextPageParam: (last) => (last.page < last.pages ? last.page + 1 : undefined),
    staleTime: Infinity,
  });
  const auto = !isError && data.pages.length % (AUTO + 1) !== 0;
  const { ref } = useInView({ rootMargin: "900px 0px", skip: !hasNextPage || !auto || isFetchingNextPage,
    onChange: (seen) => { if (seen) void fetchNextPage(); } });
  // Kho đổi giữa hai lần tải thì một món có thể lặp lại: chỉ giữ lần đầu.
  const items = [...new Map(data.pages.flatMap((p) => p.items).map((i) => [i.id, i])).values()];
  const seen = Math.min(first.total, (first.page - 1) * first.per + items.length);
  return (
    <>
      <div className="grid">{items.map((i, n) => <Card key={i.id} i={i} eager={n < 4} />)}
        {isFetchingNextPage ? Array.from({ length: 5 }, (_, n) => <div key={`s${n}`} className="card gu-skel" aria-hidden />) : null}</div>
      <div className="gu-more" aria-live="polite">
        <progress value={seen} max={first.total} aria-label="Đã xem" />
        <small>Đã xem {seen} / {first.total} món</small>
        {hasNextPage ? <a ref={ref} className="btn ghost" href={more} rel="next" aria-busy={isFetchingNextPage}
          onClick={(e) => { e.preventDefault(); void fetchNextPage(); }}>
          {isFetchingNextPage ? "Đang tải…" : isError ? "Mạng chập chờn, bấm để tải lại" : "Xem thêm món"}</a> : null}
      </div>
    </>
  );
}

export function GuGrid(props: Props) {
  const [client] = useState(() => new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } } }));
  return <QueryClientProvider client={client}><Grid key={`${props.query}|${props.first.page}`} {...props} /></QueryClientProvider>;
}
