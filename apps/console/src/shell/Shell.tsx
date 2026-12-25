import { useEffect, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigationType } from "react-router-dom";
import { Accordion } from "@ark-ui/react/accordion";
import { Dialog } from "@ark-ui/react/dialog";
import { Portal } from "@ark-ui/react/portal";
import { ChevronDown, LogOut, Menu, PencilLine, Search, Sprout, X } from "lucide-react";
import { cn } from "@/lib/cn";
import { useBackClose } from "@/lib/useBackClose";
import { useNewBuild } from "@/lib/useNewBuild";
import { useOpenGroups } from "@/lib/useOpenGroups";
import { useTabs } from "@/lib/useTabs";
import { plain } from "@/lib/text";
import { TabEditor } from "./TabEditor";
import { ALL_ITEMS, NAV, type NavItem } from "./nav";

function Brand() {
  return (
    <div className="flex items-center gap-3">
      <span className="grid h-10 w-10 place-items-center rounded-xl bg-leaf text-white">
        <Sprout size={22} aria-hidden />
      </span>
      <span className="text-[19px] font-extrabold tracking-tight text-white">ToolsAuto</span>
    </div>
  );
}

function NavRows({ items, onPick }: { items: NavItem[]; onPick?: () => void }) {
  return (
    <ul className="space-y-0.5">
      {items.map((item) => (
        <li key={item.to}>
          <NavLink
            to={item.to}
            end={item.to === "/"}
            onClick={onPick}
            replace={!!onPick /* thay nấc lịch sử của tờ menu, bấm Quay lại là về đúng màn trước */}
            className={({ isActive }) =>
              cn(
                "flex min-h-11 items-center gap-3 rounded-xl px-3 text-[15px] font-semibold transition-colors",
                isActive ? "bg-leaf text-white" : "text-[#d6ebe2] hover:bg-navy-2 hover:text-white",
              )
            }
          >
            <item.icon size={19} aria-hidden className="shrink-0" />
            <span className="min-w-0 flex-1 truncate">{item.label}</span>
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

/** Menu theo nhóm (Ark Accordion): nhóm của màn đang đứng luôn mở, nhóm khác nhớ theo lần anh mở / gập. Đang tìm thì mở hết. */
function NavList({ onPick, find = "" }: { onPick?: () => void; find?: string }) {
  const box = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const [opened, setOpened] = useOpenGroups(pathname);
  // Menu dài hơn màn hình: mở ra là thấy ngay mục đang đứng.
  useEffect(() => box.current?.querySelector('[aria-current="page"]')?.scrollIntoView({ block: "nearest" }), []);
  const want = plain(find);
  const groups = NAV.map((g) => ({ ...g, items: g.items.filter((i) => !want || plain(`${i.label} ${i.about} ${g.label}`).includes(want)) })).filter((g) => g.items.length);
  return (
    <nav ref={box} aria-label="Menu chính" className="flex-1 space-y-1.5 overflow-y-auto overscroll-contain px-3 pb-4">
      {groups.length === 0 ? <p className="px-3 text-[15px] text-[#d6ebe2]">Không có màn nào khớp.</p> : null}
      {groups.filter((g) => !g.label).map((g) => <NavRows key="top" items={g.items} onPick={onPick} />)}
      <Accordion.Root multiple value={want ? groups.map((g) => g.label) : opened} onValueChange={(d) => { if (!want) setOpened(d.value); }} className="space-y-1.5">
        {groups.filter((g) => g.label).map((g) => (
          <Accordion.Item key={g.label} value={g.label}>
            <h2>
              <Accordion.ItemTrigger className="flex min-h-10 w-full items-center justify-between gap-2 rounded-xl px-3 text-left text-[12.5px] font-extrabold uppercase tracking-[0.08em] text-[#8fc0b0] hover:bg-navy-2 hover:text-white">
                {g.label}
                <Accordion.ItemIndicator className="transition-transform data-[state=open]:rotate-180"><ChevronDown size={17} aria-hidden /></Accordion.ItemIndicator>
              </Accordion.ItemTrigger>
            </h2>
            <Accordion.ItemContent className="pt-0.5"><NavRows items={g.items} onPick={onPick} /></Accordion.ItemContent>
          </Accordion.Item>
        ))}
      </Accordion.Root>
    </nav>
  );
}

function SignOut() {
  return (
    <a href="/logout" className="mx-3 mb-4 flex min-h-11 items-center gap-3 rounded-xl px-3 text-[15px] font-semibold text-[#d6ebe2] hover:bg-navy-2 hover:text-white">
      <LogOut size={19} aria-hidden />
      Đăng xuất
    </a>
  );
}

/** Khung trang: menu navy bên trái (màn rộng) hoặc tờ trượt (điện thoại), nội dung nền xanh lá nhạt. */
export function Shell() {
  const [open, setOpen] = useState(false);
  const [find, setFind] = useState("");
  const [tabs, setTabs] = useTabs();
  const [editing, setEditing] = useState(false);
  const { pathname } = useLocation();
  const moved = useNavigationType();
  const stale = useNewBuild();
  useBackClose(open, () => setOpen(false));
  useEffect(() => { if (!open) setFind(""); }, [open]);

  // Sang màn khác thì về đầu trang; bấm Quay lại thì để trình duyệt trả đúng chỗ cũ.
  const how = useRef(moved);
  how.current = moved;
  useEffect(() => { if (how.current !== "POP") window.scrollTo(0, 0); }, [pathname]);

  // Bàn phím đang mở thì ẩn thanh dưới, nhường chỗ cho ô đang gõ.
  useEffect(() => {
    const typing = (e: FocusEvent) => {
      const el = e.target as HTMLElement;
      const on = e.type === "focusin" && el.matches("textarea, input:not([type=checkbox]):not([type=radio]):not([type=file]):not([type=range])");
      document.documentElement.toggleAttribute("data-typing", on);
    };
    document.addEventListener("focusin", typing);
    document.addEventListener("focusout", typing);
    return () => { document.removeEventListener("focusin", typing); document.removeEventListener("focusout", typing); };
  }, []);

  const here = ALL_ITEMS.find((i) => (i.to === "/" ? pathname === "/" : pathname.startsWith(i.to)));

  useEffect(() => {
    document.title = here ? `${here.label} · ToolsAuto` : "ToolsAuto";
  }, [here]);

  return (
    <div className="min-h-dvh lg:pl-[272px]">
      <a href="#noi-dung" className="fixed left-3 top-[-100px] z-50 rounded-lg bg-card px-3 py-2 font-bold focus:top-3">
        Tới nội dung chính
      </a>

      <aside className="fixed inset-y-0 left-0 hidden w-[272px] flex-col bg-navy lg:flex">
        <div className="px-5 py-5">
          <Brand />
        </div>
        <NavList />
        <SignOut />
      </aside>

      <header className="sticky top-0 z-30 flex h-14 items-center gap-3 bg-navy px-4 lg:hidden">
        <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-leaf text-white"><Sprout size={18} aria-hidden /></span>
        <span className="min-w-0 truncate text-[16px] font-extrabold text-white">{here?.label ?? "ToolsAuto"}</span>
      </header>

      {stale ? (
        <div role="status" className="sticky top-14 z-20 flex items-center justify-between gap-3 bg-leaf-soft px-4 py-2 text-[14.5px] font-semibold text-leaf-deep lg:top-0">
          Web vừa có bản mới.
          <button type="button" onClick={() => window.location.reload()} className="min-h-10 shrink-0 rounded-xl bg-leaf px-4 font-bold text-white">Tải lại</button>
        </div>
      ) : null}

      <nav aria-label="Màn hay dùng" className="fixed inset-x-0 bottom-0 z-30 flex h-[var(--tab)] overflow-hidden border-t border-line bg-card pb-[env(safe-area-inset-bottom)] lg:hidden">
        {tabs.map((to) => ALL_ITEMS.find((i) => i.to === to)!).map((t) => (
          <NavLink key={t.to} to={t.to} end={t.to === "/"} className={({ isActive }) => cn("flex min-w-0 flex-1 flex-col items-center justify-center gap-0.5 text-[12.5px] font-bold", isActive ? "text-leaf" : "text-muted")}>
            <t.icon size={21} aria-hidden />
            <span className="max-w-full truncate px-0.5">{t.short ?? t.label}</span>
          </NavLink>
        ))}
        <Dialog.Root open={open} onOpenChange={(d) => setOpen(d.open)} lazyMount unmountOnExit>
          <Dialog.Trigger className={cn("flex flex-1 flex-col items-center justify-center gap-0.5 text-[12.5px] font-bold", here && tabs.includes(here.to) ? "text-muted" : "text-leaf")}>
            <Menu size={21} aria-hidden />
            Tất cả
          </Dialog.Trigger>
          <Portal>
            <Dialog.Backdrop className="fixed inset-0 z-40 bg-navy/60" />
            <Dialog.Positioner className="fixed inset-0 z-50 flex justify-end">
              <Dialog.Content className="flex h-full w-[min(92vw,360px)] flex-col bg-navy shadow-pop">
                <div className="flex items-center justify-between px-5 py-4">
                  <Dialog.Title className="text-[16px] font-extrabold text-white">Menu</Dialog.Title>
                  <Dialog.CloseTrigger className="grid h-11 w-11 place-items-center rounded-xl text-white hover:bg-navy-2" aria-label="Đóng menu">
                    <X size={22} aria-hidden />
                  </Dialog.CloseTrigger>
                </div>
                <div className="relative px-5 pb-4">
                  <Search size={18} className="pointer-events-none absolute left-8 top-[13px] text-muted" aria-hidden />
                  <input type="search" aria-label="Tìm màn" placeholder="Tìm màn, ví dụ: giá bán" value={find} onChange={(e) => setFind(e.target.value)} className="min-h-11 w-full rounded-xl bg-paper pl-10 pr-3 text-[16px]" />
                </div>
                <button type="button" onClick={() => { setOpen(false); setEditing(true); }} className="mx-5 mb-4 flex min-h-11 items-center gap-3 rounded-xl border border-[#8fc0b0]/50 px-3 text-left text-[15px] font-bold text-white hover:bg-navy-2">
                  <PencilLine size={18} aria-hidden /> Sửa thanh dưới
                </button>
                <NavList find={find} onPick={() => setOpen(false)} />
                <SignOut />
              </Dialog.Content>
            </Dialog.Positioner>
          </Portal>
        </Dialog.Root>
      </nav>
      <TabEditor open={editing} onClose={() => setEditing(false)} tabs={tabs} onChange={setTabs} />

      <main id="noi-dung" className="mx-auto w-full max-w-[1180px] px-4 pb-[calc(var(--tab)+5rem)] pt-5 sm:px-6 lg:pb-16 lg:px-8 lg:pt-8">
        <Outlet />
      </main>
    </div>
  );
}
