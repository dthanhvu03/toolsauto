import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Dialog } from "@ark-ui/react/dialog";
import { Portal } from "@ark-ui/react/portal";
import { LogOut, Menu, Sprout, X } from "lucide-react";
import { cn } from "@/lib/cn";
import { ALL_ITEMS, NAV } from "./nav";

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

function NavList({ onPick }: { onPick?: () => void }) {
  return (
    <nav aria-label="Menu chính" className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
      {NAV.map((group) => (
        <div key={group.label || "top"}>
          {group.label ? <p className="mb-1.5 px-3 text-[12px] font-extrabold uppercase tracking-[0.08em] text-[#8fc0b0]">{group.label}</p> : null}
          <ul className="space-y-0.5">
            {group.items.map((item) => (
              <li key={item.to}>
                <NavLink
                  to={item.to}
                  end={item.to === "/"}
                  onClick={onPick}
                  className={({ isActive }) =>
                    cn(
                      "flex min-h-11 items-center gap-3 rounded-xl px-3 text-[15px] font-semibold transition-colors",
                      isActive ? "bg-leaf text-white" : "text-[#d6ebe2] hover:bg-navy-2 hover:text-white",
                    )
                  }
                >
                  <item.icon size={19} aria-hidden className="shrink-0" />
                  <span className="min-w-0 flex-1 truncate">{item.label}</span>
                  {item.old ? <span className="h-1.5 w-1.5 shrink-0 rounded-full bg-[#8fc0b0]" title="Còn mở ở bản cũ" aria-label="còn mở ở bản cũ" /> : null}
                </NavLink>
              </li>
            ))}
          </ul>
        </div>
      ))}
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
  const { pathname } = useLocation();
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

      <header className="sticky top-0 z-30 flex items-center justify-between gap-3 bg-navy px-4 py-3 lg:hidden">
        <Brand />
        <Dialog.Root open={open} onOpenChange={(d) => setOpen(d.open)} lazyMount unmountOnExit>
          <Dialog.Trigger className="grid h-11 w-11 place-items-center rounded-xl text-white hover:bg-navy-2" aria-label="Mở menu">
            <Menu size={24} aria-hidden />
          </Dialog.Trigger>
          <Portal>
            <Dialog.Backdrop className="fixed inset-0 z-40 bg-navy/60" />
            <Dialog.Positioner className="fixed inset-0 z-50 flex justify-end">
              <Dialog.Content className="flex h-full w-[min(88vw,320px)] flex-col bg-navy shadow-pop">
                <div className="flex items-center justify-between px-5 py-4">
                  <Dialog.Title className="text-[16px] font-extrabold text-white">Menu</Dialog.Title>
                  <Dialog.CloseTrigger className="grid h-11 w-11 place-items-center rounded-xl text-white hover:bg-navy-2" aria-label="Đóng menu">
                    <X size={22} aria-hidden />
                  </Dialog.CloseTrigger>
                </div>
                <NavList onPick={() => setOpen(false)} />
                <SignOut />
              </Dialog.Content>
            </Dialog.Positioner>
          </Portal>
        </Dialog.Root>
      </header>

      <main id="noi-dung" className="mx-auto w-full max-w-[1180px] px-4 pb-16 pt-6 sm:px-6 lg:px-8 lg:pt-8">
        <Outlet />
      </main>
    </div>
  );
}
