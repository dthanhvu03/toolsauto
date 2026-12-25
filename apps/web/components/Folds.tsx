"use client";
// Danh sách thẻ gập mở (Ark UI Accordion): đơn hàng, yêu cầu hỗ trợ.
import { Accordion } from "@ark-ui/react/accordion";
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

export type Fold = { id: string; head: ReactNode; body: ReactNode };

export function Folds({ items, open = [] }: { items: Fold[]; open?: string[] }) {
  return (
    <Accordion.Root className="folds" multiple defaultValue={open}>
      {items.map((f) => (
        <Accordion.Item key={f.id} value={f.id} className="fold">
          <Accordion.ItemTrigger className="fold-head">{f.head}<Accordion.ItemIndicator className="fold-go"><ChevronDown size={20} /></Accordion.ItemIndicator></Accordion.ItemTrigger>
          <Accordion.ItemContent className="fold-wrap"><div className="fold-body">{f.body}</div></Accordion.ItemContent>
        </Accordion.Item>
      ))}
    </Accordion.Root>
  );
}
