import test from 'node:test';
import assert from 'node:assert/strict';
import { detailFromPc, reviewsFromRatings, captureDetail, captureFlash, captureReviews, captureShopVouchers, flashUrl, ratingsQuery, summarizeFlash } from './buyer-read.mjs';

const ids = { shopId: '12', itemId: '34' };

function pc(extra = {}) {
  return { error: 0, data: { item: { shop_id: 12, item_id: 34, title: 'Giày bún', currency: 'VND', item_rating: { rating_star: 4.82 }, stock: 7 },
    product_price: { price: { single_value: 10143000000 }, price_before_discount: { single_value: 12000000000 } },
    product_review: { total_rating_count: 79, sold_count_display: '661' }, ...extra } };
}

test('detail DTO keeps identity and drops anything outside the field list', () => {
  const detail = detailFromPc(pc(), ids);
  assert.equal(detail.title, 'Giày bún');
  assert.equal(detail.price_raw, '10143000000');
  assert.equal(detail.price_before_raw, '12000000000');
  assert.equal(detail.rating_star, 4.82);
  assert.equal(detail.rating_count, 79);
  assert.equal(detail.sold, '661');
  assert.equal(detail.url, 'https://shopee.vn/product/12/34');
  assert.equal(JSON.stringify(detail).includes('secret'), false);
});

test('detail rejects a payload for a different product and the anti-bot gate', () => {
  assert.throws(() => detailFromPc(pc(), { shopId: '99', itemId: '34' }), /identity_mismatch/);
  assert.throws(() => detailFromPc({ error: 90309999, data: {} }, ids), /auth_required/);
});

test('reviews DTO maps one page and the star histogram', () => {
  const body = reviewsFromRatings({ error: 0, data: { has_more: true, ratings: [
    { rating_star: 5, ctime: 1763600000, author_username: 'lan', anonymous: false, comment: 'đẹp', product_items: [{ model_name: 'Hồng,Sz 21' }], images: [{}], videos: [], like_count: 2, ItemRatingReply: { comment: 'cảm ơn' } },
  ], item_rating_summary: { rating_total: 79, rating_count: [0, 0, 5, 5, 69], rcount_with_context: 17, rcount_with_media: 12 } } }, { ...ids, filter: 'all', page: 1, reachedPage: 1 });
  assert.equal(body.summary.stars[5], 69);
  assert.equal(body.summary.stars[1], 0);
  assert.equal(body.reviews[0].variant, 'Hồng,Sz 21');
  assert.equal(body.reviews[0].seller_reply, 'cảm ơn');
  assert.equal(body.reviews[0].author, 'lan');
});

function pageEmitting(json, match) {
  const page = {
    on(event, listener) { if (event === 'response') this.listener = listener; },
    off() {},
    url() { return 'https://shopee.vn/product/12/34'; },
    async goto() {
      await this.listener({ url: () => `https://shopee.vn/api/v4/${match}`, json: async () => json });
    },
    mouse: { async wheel() {} },
    async evaluate() { return false; },
  };
  return page;
}

test('ratings query maps star, comment and media filters onto one page of six', () => {
  assert.equal(ratingsQuery({ ...ids, filter: 'all', page: 1 }), 'filter=0&flag=1&itemid=34&limit=6&offset=0&shopid=12&type=0');
  assert.equal(ratingsQuery({ ...ids, filter: '2', page: 3 }), 'filter=0&flag=1&itemid=34&limit=6&offset=12&shopid=12&type=2');
  assert.equal(ratingsQuery({ ...ids, filter: 'with_comments', page: 1 }), 'filter=1&flag=1&itemid=34&limit=6&offset=0&shopid=12&type=0');
  assert.equal(ratingsQuery({ ...ids, filter: 'with_media', page: 2 }), 'filter=3&flag=1&itemid=34&limit=6&offset=6&shopid=12&type=0');
});

test('capture reads the intercepted product payload from the given page', async () => {
  const detail = await captureDetail(pageEmitting(pc(), 'pdp/get_pc'), ids, 1000);
  assert.equal(detail.item_id, '34');
});

test('missing star filter is reported instead of returning unfiltered reviews', async () => {
  const page = pageEmitting({ error: 0, data: { ratings: [], item_rating_summary: { rating_total: 0, rating_count: [0, 0, 0, 0, 0] } } }, 'item/get_ratings');
  await assert.rejects(captureReviews(page, { ...ids, filter: '1', page: 1 }, 1000), /filter_unavailable/);
});

test('summarizeFlash keeps sessions and items from flash_sale responses', () => {
  const found = [
    { error: 0, data: { sessions: [{ promotionid: 99, start_time: 1, end_time: 2 }] } },
    { error: 0, data: { items: [{ itemid: 5, shopid: 7, name: 'Món\nA', price: 100000000, price_before_discount: 200000000, stock: 3, promotionid: 99 }] } },
  ];
  found.paths = ['/api/v4/flash_sale/get_all_sessions', '/api/v4/flash_sale/flash_sale_batch_get_items', '/api/v4/pdp/get'];
  const flash = summarizeFlash(found);
  assert.equal(flash.count, 1);
  assert.deepEqual(flash.sessions, [{ promotionid: '99', start: 1, end: 2 }]);
  assert.equal(flash.items[0].name, 'Món A');
  assert.equal(flash.paths.length, 2);
  assert.throws(() => summarizeFlash(Object.assign([{ error: 90309999 }], { paths: [] })), /auth_required/);
});

test('flash sale opens the requested session page and counts items of that session', async () => {
  assert.equal(flashUrl(), 'https://shopee.vn/flash_sale');
  assert.equal(flashUrl('531876553502990'), 'https://shopee.vn/flash_sale?promotionId=531876553502990');
  const found = [{ error: 0, data: { items: [
    { itemid: 5, shopid: 7, name: 'A', price: 1, promotionid: 531876553502990 },
    { itemid: 6, shopid: 7, name: 'B', price: 1, promotionid: 42 },
  ] } }];
  found.paths = [];
  const flash = summarizeFlash(found, '531876553502990');
  assert.equal(flash.promotion_id, '531876553502990');
  assert.equal(flash.matched, 1);
  assert.equal(summarizeFlash(found).matched, undefined);
  const page = pageEmitting(found[0], 'flash_sale/flash_sale_batch_get_items');
  let opened = '';
  const goto = page.goto.bind(page);
  page.goto = async url => { opened = url; await goto(url); };
  const read = await captureFlash(page, 1000, '531876553502990');
  assert.equal(opened, 'https://shopee.vn/flash_sale?promotionId=531876553502990');
  assert.equal(read.matched, 1);
});

test('flash sale redirected to captcha after loading sessions reports captcha, not an empty success', async () => {
  const page = pageEmitting({ error: 0, data: { sessions: [{ promotionid: 1, start_time: 1, end_time: 2 }] } }, 'flash_sale/get_all_sessions');
  let here = 'https://shopee.vn/flash_sale';
  page.url = () => here;
  const goto = page.goto.bind(page);
  page.goto = async url => { await goto(url); here = 'https://shopee.vn/verify/captcha?anti_bot_tracking_id=x'; };
  await assert.rejects(captureFlash(page, 300), /captcha/);
});

test('shop vouchers are read on the given buyer tab from the shop page', async () => {
  const tab = { error: 0, data: { decoration: [{ shop_voucher: { voucher_list: [{ voucher_code: 'A' }] } }, { banner: {} }, { shop_voucher: { voucher_list: [{ voucher_code: 'B' }] } }] } };
  const page = pageEmitting(tab, 'shop/get_shop_tab');
  let opened = '';
  const goto = page.goto.bind(page);
  page.goto = async url => { opened = url; await goto(url); };
  assert.deepEqual((await captureShopVouchers(page, '77', 1000)).map(v => v.voucher_code), ['A', 'B']);
  assert.equal(opened, 'https://shopee.vn/shop/77');
  await assert.rejects(captureShopVouchers(pageEmitting({ error: 90309999 }, 'shop/get_shop_tab'), '77', 1000), /auth_required/);
});

test('captcha keeps the window up and saves a screenshot, without touching the captcha itself', async () => {
  const page = pageEmitting({ error: 0, data: { sessions: [] } }, 'flash_sale/get_all_sessions');
  let here = 'https://shopee.vn/flash_sale';
  const shots = [], bounds = [];
  page.url = () => here;
  const goto = page.goto.bind(page);
  page.goto = async url => { await goto(url); here = 'https://shopee.vn/verify/captcha'; };
  page.screenshot = async options => { shots.push(options.path); };
  page.mouse = { async wheel() {}, async move() { throw new Error('must not move the mouse on captcha'); }, async down() { throw new Error('no drag'); } };
  page.context = () => ({ async newCDPSession() { return { async send(method, params) { if (method === 'Browser.getWindowForTarget') return { windowId: 1 }; bounds.push(params.bounds.windowState); return {}; } }; } });
  await assert.rejects(captureFlash(page, 300), /captcha/);
  assert.equal(shots.length, 1);
  assert.ok(shots[0].endsWith('captcha-latest.png'));
  assert.equal(bounds.includes('minimized'), false);
});
