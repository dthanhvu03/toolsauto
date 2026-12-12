import os from 'node:os';
import path from 'node:path';
import { BridgeError } from './queue.mjs';

export const REVIEW_FILTERS = ['all', '5', '4', '3', '2', '1', 'with_comments', 'with_media'];
const PRODUCT_ORIGIN = 'https://shopee.vn';
const ANTIBOT = 90309999;

function text(value, max) {
  if (typeof value !== 'string') return '';
  return value.replace(/[\u0000-\u001f\u007f]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, max);
}

function whole(value) {
  if (typeof value === 'number' && Number.isSafeInteger(value) && value >= 0) return String(value);
  if (typeof value === 'string' && /^\d{1,18}$/.test(value)) return value;
  return null;
}

function rejectPayload(json, endpoint) {
  const code = json?.error;
  if (code === ANTIBOT) throw new BridgeError('auth_required');
  if (code !== undefined && code !== null && code !== 0) throw new BridgeError('upstream_error');
  if (!json || typeof json !== 'object') throw new BridgeError('invalid_payload');
  if (!json.data) throw new BridgeError(endpoint);
}

async function waitUntil(done, timeoutMs, tick) {
  const deadline = Date.now() + Math.max(0, timeoutMs);
  while (Date.now() < deadline) {
    if (done()) return true;
    if (tick) await tick();
    await new Promise(resolve => setTimeout(resolve, 400));
  }
  return Boolean(done());
}

async function collect(page, pageUrl, apiMatch, timeoutMs, interact) {
  const collected = [];
  const pending = [];
  const paths = [];
  const onResponse = response => {
    const url = response.url();
    if (!/\/api\/v\d+\//.test(url)) return;
    try { paths.push(new URL(url).pathname); } catch {}
    if (!url.includes(apiMatch)) return;
    pending.push(response.json().then(json => collected.push(json)).catch(() => {}));
  };
  page.on('response', onResponse);
  try {
    await page.goto(pageUrl, { waitUntil: 'domcontentloaded', timeout: timeoutMs });
    if (/\/verify\/(?:captcha|traffic)/.test(page.url())) throw new BridgeError('captcha', 503);
    if (interact) await interact(collected);
    await Promise.all(pending);
  } finally {
    page.off('response', onResponse);
    if (apiMatch === 'item/get_ratings' && collected.length === 0) {
      let location = '';
      try { location = new URL(page.url()).pathname; } catch {}
      const all = [...new Set(paths)];
      const interesting = all.filter(path => /rating|review|cmt|comment/i.test(path));
      process.stderr.write(`[buyer-read] no ratings location=${location} n=${all.length} interesting=${interesting.join(' ')}\n`);
    }
  }
  collected.paths = paths;
  return collected;
}

// Voucher shop: đọc trên tab mua hàng như chi tiết món. Trước đây dùng getShopVouchersRaw của gói npm cũ, mà gói đó
// lấy tab mở đầu tiên của context = tab portal Affiliate: mỗi lượt voucher chuyển portal sang trang shop, link rút gọn
// kế tiếp phải mở lại portal (~6–7 giây) và quá hạn 6 giây của bot (PLAN-217, log 12/12 04:10–04:13Z).
export function vouchersFromTab(json) {
  return (json?.data?.decoration ?? []).flatMap(row => row?.shop_voucher?.voucher_list ?? []);
}

export async function captureShopVouchers(page, shopId, timeoutMs) {
  const found = await collect(page, `${PRODUCT_ORIGIN}/shop/${shopId}`, 'shop/get_shop_tab', timeoutMs, async collected => {
    await waitUntil(() => collected.length > 0, Math.min(timeoutMs, 30000));
  });
  const tab = found.find(json => json?.data);
  if (!tab && found.some(json => json?.error === ANTIBOT)) throw new BridgeError('auth_required');
  return tab ? vouchersFromTab(tab) : [];
}

export function detailFromPc(json, ids) {
  rejectPayload(json, 'product_unavailable');
  const item = json.data.item;
  const price = json.data.product_price?.price;
  if (!item || !price) throw new BridgeError('product_unavailable');
  const shopId = whole(item.shop_id);
  const itemId = whole(item.item_id);
  if (shopId !== ids.shopId || itemId !== ids.itemId) throw new BridgeError('identity_mismatch');
  const before = json.data.product_price.price_before_discount;
  const priceRaw = whole(price.single_value);
  const beforeRaw = before ? whole(before.single_value) : null;
  if (!priceRaw) throw new BridgeError('invalid_payload');
  const review = json.data.product_review ?? {};
  const rating = item.item_rating?.rating_star;
  const title = text(item.title, 300);
  if (!title) throw new BridgeError('missing_name');
  return {
    shop_id: shopId,
    item_id: itemId,
    title,
    currency: item.currency || 'VND',
    price_raw: priceRaw,
    price_before_raw: beforeRaw && beforeRaw !== priceRaw ? beforeRaw : null,
    rating_star: typeof rating === 'number' && Number.isFinite(rating) ? Math.round(rating * 100) / 100 : null,
    rating_count: Number(whole(review.total_rating_count ?? review.cmt_count) ?? 0),
    sold: text(review.sold_count_display ?? review.historical_sold_display ?? review.global_sold_display ?? '', 40) || null,
    stock: whole(item.stock ?? item.normal_stock),
    url: `${PRODUCT_ORIGIN}/product/${shopId}/${itemId}`,
  };
}

function oneReview(row) {
  const star = Number(row?.rating_star);
  return {
    star: Number.isInteger(star) && star >= 1 && star <= 5 ? star : null,
    author: row?.anonymous ? null : text(row?.author_username, 64) || null,
    created_at: Number.isFinite(row?.ctime) ? new Date(row.ctime * 1000).toISOString() : null,
    variant: text(row?.product_items?.[0]?.model_name, 120) || null,
    comment: text(row?.comment, 1000),
    seller_reply: text(row?.ItemRatingReply?.comment, 500) || null,
    image_count: Array.isArray(row?.images) ? row.images.length : 0,
    video_count: Array.isArray(row?.videos) ? row.videos.length : 0,
    like_count: Number(whole(row?.like_count) ?? 0),
  };
}

export function reviewsFromRatings(json, request) {
  rejectPayload(json, 'reviews_unavailable');
  const data = json.data;
  if (!data || !Array.isArray(data.ratings)) throw new BridgeError('reviews_unavailable');
  const summary = data.item_rating_summary;
  const counts = Array.isArray(summary?.rating_count) ? summary.rating_count : [];
  return {
    shop_id: request.shopId,
    item_id: request.itemId,
    filter: request.filter,
    page: request.reachedPage,
    requested_page: request.page,
    has_more: data.has_more !== false && data.ratings.length === 6 && request.reachedPage < 10,
    summary: summary ? {
      rating_total: Number(whole(summary.rating_total) ?? 0),
      stars: {
        1: Number(counts[0] ?? 0),
        2: Number(counts[1] ?? 0),
        3: Number(counts[2] ?? 0),
        4: Number(counts[3] ?? 0),
        5: Number(counts[4] ?? 0),
      },
      with_comments: summary.rcount_with_context === undefined ? null : Number(summary.rcount_with_context),
      with_media: summary.rcount_with_media === undefined ? null : Number(summary.rcount_with_media),
    } : null,
    reviews: data.ratings.slice(0, 6).map(oneReview),
  };
}

export async function captureDetail(page, ids, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  const found = await collect(page, `${PRODUCT_ORIGIN}/product/${ids.shopId}/${ids.itemId}`, 'pdp/get_pc', timeoutMs, async collected => {
    await waitUntil(() => collected.length > 0, Math.max(1, deadline - Date.now()));
  });
  const json = found.at(-1);
  if (!json) throw new BridgeError('product_unavailable');
  return detailFromPc(json, ids);
}

export function ratingsQuery(request) {
  const stars = { 1: 1, 2: 2, 3: 3, 4: 4, 5: 5 };
  const filter = request.filter === 'with_comments' ? 1 : request.filter === 'with_media' ? 3 : 0;
  const type = stars[request.filter] ?? 0;
  const offset = (request.page - 1) * 6;
  return `filter=${filter}&flag=1&itemid=${request.itemId}&limit=6&offset=${offset}&shopid=${request.shopId}&type=${type}`;
}

async function readRatings(page, request) {
  return page.evaluate(async query => {
    const response = await fetch(`/api/v2/item/get_ratings?${query}`, { credentials: 'include' });
    return response.json();
  }, ratingsQuery(request));
}

async function clickFilter(page, filter) {
  return page.evaluate(name => {
    const chips = Array.from(document.querySelectorAll('.product-rating-overview__filter'));
    const labelled = chips.map(node => ({ node, label: (node.textContent || '').trim().toLowerCase() }));
    let hit;
    if (/^[1-5]$/.test(name)) hit = labelled.find(item => item.label.startsWith(`${name} `));
    else if (name === 'with_comments') hit = labelled.find(item => /comment|bình luận|binh luan|komentar|評論|评论/.test(item.label));
    else if (name === 'with_media') hit = labelled.find(item => /media|hình|hinh|foto|照片|相片/.test(item.label));
    if (!hit) return false;
    hit.node.click();
    return true;
  }, filter);
}

async function clickNext(page) {
  return page.evaluate(() => {
    const next = document.querySelector('.product-ratings__page-controller .shopee-icon-button--right');
    if (!next || next.disabled) return false;
    next.click();
    return true;
  });
}

// Gặp captcha: chụp màn hình để chủ bot thấy ngay, giữ cửa sổ hiện và giữ nguyên tab captcha để chủ bot kéo tay.
// Cầu nối không phân tích hay tự giải captcha.
export const CAPTCHA_SHOT = process.env.SHOPEE_CAPTCHA_SHOT || path.join(os.homedir(), '.shopee-mcp', 'captcha-latest.png');

async function withPaintedWindow(page, fn) {
  let cdp;
  let windowId;
  try {
    if (typeof page.context === 'function') {
      cdp = await page.context().newCDPSession(page);
      windowId = (await cdp.send('Browser.getWindowForTarget')).windowId;
      await cdp.send('Browser.setWindowBounds', { windowId, bounds: { windowState: 'normal' } });
      await cdp.send('Browser.setWindowBounds', {
        windowId,
        bounds: { left: 40, top: 20, width: 1200, height: 860 },
      });
    }
  } catch (error) {
    process.stderr.write(`[buyer-read] window_show_failed ${text(error?.message || '', 160)}\n`);
    cdp = undefined;
  }
  let keepVisible = false;
  try {
    return await fn();
  } catch (error) {
    keepVisible = error instanceof BridgeError && error.code === 'captcha';
    if (keepVisible && typeof page.screenshot === 'function') {
      await page.screenshot({ path: CAPTCHA_SHOT, timeout: 5000 })
        .then(() => process.stderr.write(`[buyer-read] captcha shot=${CAPTCHA_SHOT}\n`))
        .catch(shotError => process.stderr.write(`[buyer-read] captcha_shot_failed ${text(shotError?.message || '', 120)}\n`));
    }
    throw error;
  } finally {
    if (cdp && windowId !== undefined && !keepVisible) {
      await cdp.send('Browser.setWindowBounds', { windowId, bounds: { windowState: 'minimized' } }).catch(() => {});
    }
  }
}

export async function captureReviews(page, request, timeoutMs) {
  return withPaintedWindow(page, () => readReviews(page, request, timeoutMs));
}

async function readReviews(page, request, timeoutMs) {
  const deadline = Date.now() + timeoutMs;
  const remaining = () => Math.max(1, deadline - Date.now());
  let reachedPage = 1;
  let direct = false;
  const found = await collect(
    page,
    `${PRODUCT_ORIGIN}/product/${request.shopId}/${request.itemId}`,
    'item/get_ratings',
    timeoutMs,
    async collected => {
      if (page.bringToFront) await page.bringToFront();
      const count = () => collected.length;
      let ticks = 0;
      const loaded = await waitUntil(() => count() > 0, remaining(), async () => {
        ticks += 1;
        if (page.bringToFront) await page.bringToFront();
        if (page.mouse?.move) await page.mouse.move(680, 400);
        if (page.mouse) await page.mouse.wheel(0, 900);
        await page.evaluate(() => {
          const node = document.querySelector('.product-ratings') || document.querySelector('.product-rating-overview') || document.querySelector('#product-rating');
          if (node) {
            node.scrollIntoView({ block: 'center' });
            return;
          }
          for (const box of [document.scrollingElement, document.documentElement, document.body]) {
            if (box && box.scrollHeight > box.clientHeight + 40) box.scrollTop += 1400;
          }
        });
        if (ticks === 4 && count() === 0) {
          const json = await readRatings(page, request).catch(() => null);
          if (json && typeof json === 'object') {
            collected.push(json);
            direct = true;
          }
        }
      });
      if (!loaded) return;
      if (direct) {
        reachedPage = request.page;
        return;
      }
      if (request.filter !== 'all') {
        const before = count();
        if (!(await clickFilter(page, request.filter))) throw new BridgeError('filter_unavailable');
        const applied = await waitUntil(() => count() > before, Math.min(12000, remaining()));
        if (!applied) throw new BridgeError('filter_unavailable');
      }
      for (let next = 2; next <= request.page; next += 1) {
        const before = count();
        if (!(await clickNext(page))) break;
        if (!(await waitUntil(() => count() > before, Math.min(12000, remaining())))) break;
        reachedPage = next;
      }
    },
  );
  const json = found.at(-1);
  if (!json) throw new BridgeError('reviews_unavailable');
  return reviewsFromRatings(json, { ...request, reachedPage });
}

// Flash Sale (chủ bot 09/12: thử lấy danh sách món Flash qua trình duyệt đã đăng nhập).
// Mở trang /flash_sale như người dùng rồi đọc các phản hồi flash_sale/* chính trang tải; không tự gọi API.
// Có promotionId thì mở đúng khung giờ đó (shopee.vn/flash_sale?promotionId=…), kể cả khung sắp mở.
export function flashUrl(promotionId = null) {
  return promotionId ? `${PRODUCT_ORIGIN}/flash_sale?promotionId=${promotionId}` : `${PRODUCT_ORIGIN}/flash_sale`;
}

export async function captureFlash(page, timeoutMs, promotionId = null) {
  return withPaintedWindow(page, () => readFlash(page, timeoutMs, promotionId));
}

async function readFlash(page, timeoutMs, promotionId) {
  const deadline = Date.now() + timeoutMs;
  const remaining = () => Math.max(1, deadline - Date.now());
  const found = await collect(page, flashUrl(promotionId), 'flash_sale/', timeoutMs, async collected => {
    const hasItems = () => collected.some(json => Array.isArray(json?.data?.items) && json.data.items.length > 0);
    await waitUntil(hasItems, Math.min(remaining(), 20000), async () => {
      if (page.mouse) await page.mouse.wheel(0, 700);
    });
  });
  const flash = summarizeFlash(found, promotionId);
  // Chẩn đoán lượt thử: trang cuối cùng mở ra và các API trang đã gọi (không có dữ liệu khách).
  try { flash.location = new URL(page.url()).pathname; } catch { flash.location = ''; }
  // Trang bị chuyển sang captcha giữa chừng (sau khi đã tải danh sách khung): báo captcha, không báo «ok, 0 món»,
  // để web nghỉ COOLDOWN thay vì mở lại ở khung sau (lượt thử 12/12 04:27Z).
  if (!flash.count && /\/verify\/(?:captcha|traffic)/.test(flash.location)) throw new BridgeError('captcha', 503);
  try { flash.title = text(await page.title(), 80); } catch { flash.title = ''; }
  flash.api_paths = [...new Set(found.paths || [])].slice(0, 40);
  return flash;
}

// promotionId: khung được hỏi. `matched` đếm món mang đúng mã khung đó, để bên gọi biết trang có mở đúng khung
// không (Shopee có thể chuyển về khung đang diễn ra khi mã đã hết hạn).
export function summarizeFlash(found, promotionId = null) {
  let sessions = [];
  let antibot = false;
  const items = new Map();
  let keys = [];
  for (const json of found) {
    if (json?.error === ANTIBOT) antibot = true;
    const data = json?.data;
    if (!data || typeof data !== 'object') continue;
    if (Array.isArray(data.sessions)) {
      sessions = data.sessions.slice(0, 12).map(row => ({
        promotionid: whole(row.promotionid), start: row.start_time ?? null, end: row.end_time ?? null,
      }));
    }
    for (const row of Array.isArray(data.items) ? data.items : []) {
      const itemId = whole(row?.itemid);
      if (!itemId) continue;
      if (!keys.length) keys = Object.keys(row).slice(0, 60);
      items.set(itemId, {
        item_id: itemId, shop_id: whole(row.shopid), name: text(row.name, 120), price: whole(row.price),
        price_before: whole(row.price_before_discount), stock: whole(row.stock), flash_stock: whole(row.flash_sale_stock),
        promotionid: whole(row.promotionid),
      });
    }
  }
  if (!items.size && antibot) throw new BridgeError('auth_required');
  const paths = [...new Set(found.paths || [])].filter(path => path.includes('flash_sale')).slice(0, 20);
  const summary = { sessions, count: items.size, items: [...items.values()].slice(0, 300), keys, paths, responses: found.length };
  if (promotionId) {
    summary.promotion_id = String(promotionId);
    summary.matched = [...items.values()].filter(item => item.promotionid === summary.promotion_id).length;
  }
  return summary;
}

