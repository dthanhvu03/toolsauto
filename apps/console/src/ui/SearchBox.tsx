import { useEffect, useState } from "react";
import { Field } from "./Field";

/** Ô tìm: gõ xong khoảng 0,4 giây mới tìm, đỡ gọi máy chủ từng chữ. */
export function SearchBox({ label, value, onSearch, placeholder, wrapClass = "w-full sm:w-72" }: { label: string; value: string; onSearch: (v: string) => void; placeholder: string; wrapClass?: string }) {
  const [text, setText] = useState(value);
  // Chỉ thay chữ khi giá trị đổi từ ngoài: đang gõ «tai » mà ghi lại «tai» thì mất dấu cách, thành «tainghe».
  useEffect(() => setText((t) => (t.trim() === value ? t : value)), [value]);
  useEffect(() => {
    if (text.trim() === value) return;
    const t = setTimeout(() => onSearch(text.trim()), 400);
    return () => clearTimeout(t);
  }, [text, value, onSearch]);
  return <Field label={label} hideLabel search type="search" placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} wrapClass={wrapClass} />;
}
