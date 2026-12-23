/** Khách dán link (hay cả câu chia sẻ kèm link) thay vì gõ tên món. */
export const isLink = (s: string) => /(https?:\/\/|shopee\.vn|shp\.ee|shope\.ee|tiktok\.com)/i.test(s);
