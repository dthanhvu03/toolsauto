import { Toast, Toaster, createToaster } from "@ark-ui/react/toast";
import { CircleAlert, CircleCheck, X } from "lucide-react";

export const toaster = createToaster({ placement: "bottom-end", overlap: false, gap: 10, max: 4 });

export const say = {
  ok: (text: string) => toaster.create({ title: text, type: "success", duration: 5000 }),
  fail: (error: unknown) =>
    toaster.create({
      title: error instanceof Error ? error.message : "Không làm được, thử lại sau.",
      type: "error",
      duration: 9000,
    }),
};

/** Chỗ hiện tin báo kết quả. Đặt một lần ở gốc ứng dụng. */
export function Toasts() {
  return (
    <Toaster toaster={toaster}>
      {(toast) => (
        <Toast.Root
          key={toast.id}
          className="flex w-[min(92vw,380px)] items-start gap-3 rounded-2xl bg-navy px-4 py-3 text-white shadow-pop"
        >
          {toast.type === "error" ? (
            <CircleAlert size={20} className="mt-0.5 shrink-0 text-[#ffb4b9]" aria-hidden />
          ) : (
            <CircleCheck size={20} className="mt-0.5 shrink-0 text-mint" aria-hidden />
          )}
          <Toast.Title className="min-w-0 flex-1 text-[14.5px] font-semibold wrap-anywhere">{toast.title}</Toast.Title>
          <Toast.CloseTrigger className="-mr-1 grid h-8 w-8 shrink-0 place-items-center rounded-lg text-[#cfe6dc] hover:bg-navy-2" aria-label="Đóng tin báo">
            <X size={16} aria-hidden />
          </Toast.CloseTrigger>
        </Toast.Root>
      )}
    </Toaster>
  );
}
