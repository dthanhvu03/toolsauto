"use client";
// Khu «Có link món rồi?» dưới khu mã: hai cách dán link nằm chung một khung, chọn bằng thẻ.
import { Tabs } from "@ark-ui/react/tabs";
import { VoucherBox } from "./VoucherBox";
import { VoucherFinder } from "./VoucherFinder";

export function VoucherTools({ offers }: { offers: { fb: string; ig: string } }) {
  return (
    <section className="vtools" id="dan-link" aria-labelledby="dan-link-h">
      <h2 id="dan-link-h">Có link món rồi?</h2>
      <Tabs.Root defaultValue="tim">
        <Tabs.List className="vchips two" aria-label="Cách tìm mã cho món">
          <Tabs.Trigger value="tim">Tìm mã cho món</Tabs.Trigger>
          <Tabs.Trigger value="kenh">Mã Facebook / Instagram</Tabs.Trigger>
        </Tabs.List>
        <Tabs.Content value="tim"><VoucherFinder /></Tabs.Content>
        <Tabs.Content value="kenh"><VoucherBox offers={offers} /></Tabs.Content>
      </Tabs.Root>
    </section>
  );
}
