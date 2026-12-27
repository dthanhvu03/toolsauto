import logging
import os
import re
import tempfile
import threading

from toolsauto.constants import JobStatus

# Owner bấm "Chia sẻ" từ app TikTok thì tin kèm cả chữ mô tả, không phải link trần.
_URL_RE = re.compile(r"https?://\S+")

logger = logging.getLogger(__name__)

class TelegramEventRouter:
    def __init__(self, client, command_handler):
        self.client = client
        self.command_handler = command_handler

    def dispatch(self, update: dict):
        if "message" in update:
            self._handle_message(update["message"])
        elif "callback_query" in update:
            self._handle_callback_query(update["callback_query"])

    def _handle_message(self, message: dict):
        media = message.get("video") or message.get("document")
        if media:
            self._handle_studio_file(media, message.get("caption") or "")
            return
        text = message.get("text", "")
        if text.startswith("/"):
            parts = text.split()
            cmd = parts[0][1:].split("@")[0].lower()
            args = parts[1:]
            self.command_handler.handle_command(cmd, args)
            return

        # ADR-034: trước đây mọi tin không phải lệnh đều bị vứt — kể cả link Owner gửi vào.
        found = _URL_RE.search(text or "")
        if found:
            self._handle_link(found.group(0).rstrip(".,;)"))

    def _handle_link(self, url: str):
        """
        ADR-034 — link kênh ⇒ nguồn tự quét; link video ⇒ material + xử lý nền ngay.

        Đi qua `feature_hooks` chứ không import thẳng `viral_intake`: import-linter chặn
        feature gọi feature (ADR-007). Không bao giờ ném: lỗi chỉ thành tin nhắn.
        """
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        try:
            with SessionLocal() as db:
                res = feature_hooks.call("viral.add_link", db, url) or {}
        except Exception as exc:
            logger.exception("[Telegram] add_link failed")
            self.client.send_message(f"❌ Không thêm được link: {str(exc)[:150]}")
            return

        msg = str(res.get("msg") or "")
        if not res.get("ok"):
            self.client.send_message(f"⚠️ {msg}")
            return

        if res.get("kind") == "source":
            self.client.send_message(f"✅ Đã thêm nguồn tự quét.\n{msg}")
            return

        material_id = res.get("id")
        self.client.send_message(
            f"✅ {msg}\n⏳ Đang tải và xử lý… sẽ gửi video kèm caption khi xong.",
            reply_markup={"inline_keyboard": [[
                {"text": "➕ Thêm cả kênh này làm nguồn", "callback_data": f"src:{material_id}"},
            ]]},
        )
        self._process_material_async(material_id)

    def _process_material_async(self, material_id: int):
        def _run():
            from toolsauto.core import feature_hooks
            from toolsauto.core.database.core import SessionLocal
            try:
                with SessionLocal() as db:
                    res = feature_hooks.call("viral.process_one", db, material_id)
                # `process_material` TỪ CHỐI bằng giá trị trả về chứ không bằng ngoại lệ (sai
                # trạng thái, thiếu ffmpeg, trùng nội dung…). Bỏ qua nó thì Owner nhận lời hứa
                # "sẽ gửi khi xong" rồi im lặng vĩnh viễn — không lỗi, không tin, không gì cả.
                ok, msg = res if isinstance(res, tuple) else (True, "")
                if not ok:
                    self.client.send_message(f"⚠️ Không xử lý được #{material_id}: {msg}")
            except Exception:
                logger.exception("[Telegram] process_one #%s failed", material_id)
                self.client.send_message(f"❌ Xử lý video #{material_id} thất bại — xem log.")

        threading.Thread(target=_run, name=f"tg-process-{material_id}", daemon=True).start()

    def _handle_download_reup(self, callback_id: str, token: str, message_id):
        self.client.answer_callback_query(callback_id, "Đã nhận yêu cầu, đang đưa file vào reup…")

        def _run():
            from toolsauto.core import feature_hooks
            from toolsauto.core.database.core import SessionLocal

            try:
                with SessionLocal() as db:
                    result = feature_hooks.call("viral.reup_download", db, token) or {}
                if not result.get("ok"):
                    self.client.send_message("⚠️ " + str(result.get("msg") or "Không đưa được file vào reup."))
                    return
                material_id = int(result["id"])
                if result.get("replayed"):
                    if result.get("status") == "NEW":
                        self._process_material_async(material_id)
                        if message_id:
                            try:
                                self.client.edit_message_reply_markup(message_id)
                            except Exception:
                                logger.warning("[Telegram] Could not clear consumed reup button for token %s", token[:8])
                        self.client.send_message(
                            f"✅ Đã nhận video #{material_id}; tiếp tục xử lý file đã tải…"
                        )
                        return
                    if message_id:
                        try:
                            self.client.edit_message_reply_markup(message_id)
                        except Exception:
                            logger.warning("[Telegram] Could not clear consumed reup button for token %s", token[:8])
                    self.client.send_message(f"ℹ️ File này đã được nhận vào reup ở video #{material_id}.")
                    return
                self._process_material_async(material_id)
                if message_id:
                    try:
                        self.client.edit_message_reply_markup(message_id)
                    except Exception:
                        logger.warning("[Telegram] Could not clear consumed reup button for token %s", token[:8])
                self.client.send_message(f"✅ Đã nhận video #{material_id}; bắt đầu xử lý file đã tải…")
            except Exception:
                logger.exception("[Telegram] downloaded file reup failed for token %s", token[:8])
                self.client.send_message("❌ Không đưa được file vào reup — xem log.")

        threading.Thread(target=_run, name=f"tg-reup-download-{token[:8]}", daemon=True).start()

    # ── PLAN-106 P4: Studio ─────────────────────────────────────────────────

    def _handle_studio_file(self, media: dict, caption: str):
        """
        File video gửi vào chat → dự án Studio (flow ``upload``). Chữ kèm theo = tên kênh (khớp thì gắn).
        Tải về thư mục tạm rồi giao cho hook ``studio.accept_local_file`` — hook chuyển file vào hộp thư
        Studio (``move``), nên file tạm không ở lại. Không bao giờ ném.
        """
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        name = media.get("file_name") or f"telegram_{media.get('file_unique_id', 'video')}.mp4"
        mime = str(media.get("mime_type") or "")
        if not (mime.startswith("video/") or name.lower().endswith((".mp4", ".mov", ".mkv", ".webm", ".m4v"))):
            return
        if int(media.get("file_size") or 0) > self.client.MAX_DOWNLOAD_BYTES:
            self.client.send_message("⚠️ File quá 20 MB — Telegram không cho bot tải. Gửi qua web hoặc thư mục Drive Studio/Inbox.")
            return
        fd, tmp = tempfile.mkstemp(prefix="tg_studio_", suffix=os.path.splitext(name)[1] or ".mp4")
        os.close(fd)
        try:
            if not self.client.download_file(media["file_id"], tmp):
                self.client.send_message("❌ Không tải được file từ Telegram.")
                return
            with SessionLocal() as db:
                res = feature_hooks.call("studio.accept_local_file", db, tmp, name, channel_hint=caption) or {}
            self.client.send_message(f"🎬 Đã nhận vào Studio (việc #{res.get('task_id')}){res.get('note', '')}. Xong sẽ gửi bản dựng để duyệt.")
        except Exception as exc:
            logger.exception("[Telegram] studio file failed")
            self.client.send_message(f"❌ Studio không nhận được file: {str(exc)[:150]}")
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def _handle_studio_review(self, callback_id: str, action: str, project_id: int, message_id):
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        hook = "studio.approve" if action == "sok" else "studio.reject"
        with SessionLocal() as db:
            ok, msg = feature_hooks.call(hook, db, project_id)
        self.client.answer_callback_query(callback_id, msg[:180], show_alert=not ok)
        if ok and message_id:
            self.client.edit_message_reply_markup(message_id)
            self.client.send_message(f"{'✅' if action == 'sok' else '🗑'} Studio #{project_id}: {msg}")

    def _handle_growth(self, callback_id: str, target: str, message_id):
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        with SessionLocal() as db:
            ok, msg, follow_up = feature_hooks.call("growth.callback", db, target)
        self.client.answer_callback_query(callback_id, msg[:180], show_alert=not ok)
        if ok and message_id and not target.startswith(("on", "off")):
            self.client.edit_message_reply_markup(message_id)
        if follow_up:
            self.client.send_message(follow_up, reply_markup={"inline_keyboard": [[
                {"text": "✅ Đăng", "callback_data": f"gr:ok:{target.split(':')[-1]}"},
                {"text": "🚫 Bỏ", "callback_data": f"gr:no:{target.split(':')[-1]}"},
            ]]})

    def _handle_callback_query(self, query: dict):
        callback_id = query.get("id")
        data = query.get("data", "")
        message = query.get("message", {})
        message_id = message.get("message_id")
        user = query.get("from", {}).get("first_name", "User")

        if ":" not in data: return
        action, target_id = data.split(":", 1)
        
        try:
            if action == "approve":
                self._handle_approve(callback_id, int(target_id), message_id, user)
            elif action == "treup":
                self._handle_download_reup(callback_id, target_id, message_id)
            elif action == "cancel":
                self._handle_cancel(callback_id, int(target_id), message_id, user)
            elif action.startswith("style"):
                self._handle_style(callback_id, data, int(target_id), message_id, user)
            elif action == "src":
                self._handle_add_source(callback_id, int(target_id))
            # ADR-037: điều khiển luồng video
            elif action in ("scan", "tgsrc", "xuly", "gui", "khung"):
                self._handle_video_action(callback_id, action, int(target_id))
            elif action == "cut":
                self._handle_cut(callback_id, target_id)
            # ADR-041: chia video dài thành nhiều phần
            elif action == "chia":
                self._handle_split_ask(callback_id, int(target_id))
            elif action == "chian":
                self._handle_split_propose(callback_id, target_id)
            elif action == "chiaok":
                self._handle_split_apply(callback_id, int(target_id))
            # ADR-042: đã đăng / lùi lại
            elif action in ("dadang", "chuadang"):
                self._handle_posted(callback_id, action, int(target_id))
            elif action == "bq":
                self._handle_buffer_queue(callback_id, target_id)
            elif action == "hen":
                self._handle_schedule_ask(callback_id, target_id)
            elif action == "mhuy":
                self._handle_cancel_material(callback_id, target_id)
            elif action == "hp":
                self._handle_schedule_times(callback_id, target_id)
            elif action == "ht":
                self._handle_schedule_pick(callback_id, target_id)
            elif action == "bhen":
                self._handle_post_times(callback_id, target_id)
            elif action.startswith("bw"):
                from toolsauto.features.buffer.when import PRESETS

                if action[2:] in PRESETS:
                    self._handle_post_preset(callback_id, action, target_id)
                else:
                    self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            elif action == "bhuy":
                self._handle_cancel_ask(callback_id, target_id)
            elif action == "bhok":
                self._handle_cancel_do(callback_id, target_id)
            elif action == "pgask":
                self._handle_page_ask(callback_id, target_id)
            elif action == "pg":
                self._handle_page_set(callback_id, target_id)
            elif action == "bso":
                self._handle_buffer_channel(callback_id, target_id)
            elif action in ("bnow", "binf", "btop", "bbot", "bdrf", "bdup", "bdel", "bdyes", "bmore"):
                self._handle_buffer_post(callback_id, action, target_id)
            elif action == "donrac":
                self._handle_donrac_callback(callback_id, target_id)
            elif action in ("sok", "sno"):
                self._handle_studio_review(callback_id, action, int(target_id), message_id)
            elif action == "gr":  # PLAN-158: Threads Kéo khách
                self._handle_growth(callback_id, target_id, message_id)
        except Exception as e:
            logger.exception("[Telegram] Callback failed")
            self.client.answer_callback_query(callback_id, f"❌ Lỗi: {e}")

    # ── ADR-037 ─────────────────────────────────────────────────────────────

    _HOOK_BY_ACTION = {
        "scan": "viral.scan_source",
        "tgsrc": "viral.toggle_source",
        "gui": "viral.resend_material",
    }

    def _handle_video_action(self, callback_id: str, action: str, target_id: int):
        """Quét nguồn / bật-tắt nguồn / xử lý video / gửi lại / mở dải khung hình."""
        if action == "khung":
            self._handle_frames(callback_id, target_id)
            return
        if action == "xuly":
            # Xử lý mất hàng phút ⇒ trả lời ngay rồi chạy nền, đừng để nút quay mãi.
            self.client.answer_callback_query(callback_id, "⏳ Đang xử lý…")
            self.client.send_message(f"⏳ Đang xử lý video #{target_id}… sẽ gửi khi xong.")
            self._process_material_async(target_id)
            return

        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        hook = self._HOOK_BY_ACTION[action]
        # Quét nguồn mất hàng chục giây; "Gửi lại" phải TẢI LÊN cả video — chạy thẳng trên
        # luồng poller thì nút quay cho tới khi callback hết hạn và bot đứng im suốt lượt tải.
        # Chỉ bật/tắt nguồn là rẻ, làm ngay được.
        if action in ("scan", "gui"):
            self.client.answer_callback_query(
                callback_id, "🔍 Đang quét…" if action == "scan" else "📤 Đang gửi lại…"
            )

            def _run():
                try:
                    with SessionLocal() as db:
                        res = feature_hooks.call(hook, db, target_id) or {}
                    msg = str(res.get("msg") or "")
                    if not res.get("ok"):
                        self.client.send_message("⚠️ " + msg)
                    elif action == "scan":
                        # Quét xong mà im thì Owner không biết có tìm được gì không. Còn "Gửi
                        # lại" thì chính video gửi tới đã là câu trả lời, thêm tin là thừa.
                        self.client.send_message("✅ " + msg)
                except Exception:
                    logger.exception("[Telegram] %s #%s hỏng", action, target_id)
                    self.client.send_message(f"❌ Thao tác trên #{target_id} hỏng — xem log.")

            threading.Thread(target=_run, name=f"tg-{action}-{target_id}", daemon=True).start()
            return

        with SessionLocal() as db:
            res = feature_hooks.call(hook, db, target_id) or {}
        msg = str(res.get("msg") or "")
        self.client.answer_callback_query(callback_id, ("✅ " if res.get("ok") else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if res.get("ok") else "⚠️ ") + msg)

    def _handle_frames(self, callback_id: str, material_id: int):
        """Gửi ảnh lưới 4×3 + 12 nút ghi phút. Telegram không cho bấm vào vùng trong ảnh."""
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        with SessionLocal() as db:
            res = feature_hooks.call("viral.material_frames", db, material_id) or {}
        frames = res.get("frames") or []
        if not frames:
            self.client.answer_callback_query(callback_id, "⚠️ Chưa có khung hình")
            self.client.send_message(
                f"⚠️ Video #{material_id} chưa có khung hình. Bấm ⚙️ Xử lý một lần là tool trích luôn."
            )
            return

        self.client.answer_callback_query(callback_id, "✂️ Chọn khung bên dưới")
        rows, hang = [], []
        for _idx, sec in frames:
            hang.append({"text": f"{sec // 60}:{sec % 60:02d}", "callback_data": f"cut:{material_id}:{sec}"})
            if len(hang) == 4:
                rows.append(hang); hang = []
        if hang:
            rows.append(hang)

        markup = {"inline_keyboard": rows}
        sheet = res.get("sheet")
        caption = (
            f"✂️ <b>Chọn đoạn cắt cho #{material_id}</b>\n"
            "Bấm mốc có cảnh đáng lấy — tool cắt lại từ đó rồi gửi video mới."
        )
        if sheet:
            self.client.send_photo(sheet, caption)
        self.client.send_message(caption if not sheet else "👆 Chọn mốc:", reply_markup=markup)

    def _handle_cut(self, callback_id: str, target: str):
        """``cut:<material_id>:<giây>`` — đặt mốc rồi xử lý lại."""
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        material_id, _, sec = str(target).partition(":")
        if not material_id.isdigit() or not sec.isdigit():
            self.client.answer_callback_query(callback_id, "⚠️ Mốc không hợp lệ")
            return
        material_id, sec = int(material_id), int(sec)

        with SessionLocal() as db:
            res = feature_hooks.call("viral.set_clip", db, material_id, sec, None) or {}
        if not res.get("ok"):
            self.client.answer_callback_query(callback_id, "⚠️ " + str(res.get("msg"))[:180])
            self.client.send_message("⚠️ " + str(res.get("msg")))
            return

        self.client.answer_callback_query(callback_id, f"✂️ Cắt từ {sec // 60}:{sec % 60:02d}")
        self.client.send_message(
            f"✂️ Đã đặt mốc {sec // 60}:{sec % 60:02d} cho #{material_id} — đang cắt lại…"
        )
        self._process_material_async(material_id)

    # ── ADR-042: đã đăng ────────────────────────────────────────────────────

    def _handle_posted(self, callback_id: str, action: str, material_id: int):
        """
        ``dadang:<id>`` / ``chuadang:<id>``. Rẻ (đổi trạng thái + dời file) ⇒ chạy thẳng.

        Tin trả lời mang nút NGƯỢC LẠI: bấm nhầm là chuyện thường, lùi được ngay tại chỗ thì
        Owner mới dám bấm.
        """
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        hook = "viral.mark_posted" if action == "dadang" else "viral.unmark_posted"
        with SessionLocal() as db:
            res = feature_hooks.call(hook, db, material_id) or {}
        msg = str(res.get("msg") or "")
        if not res.get("ok"):
            self.client.answer_callback_query(callback_id, "⚠️ " + msg[:180])
            self.client.send_message("⚠️ " + msg)
            return

        self.client.answer_callback_query(callback_id, msg[:180])
        nguoc = (
            {"text": "↩️ Chưa đăng (bấm nhầm)", "callback_data": f"chuadang:{material_id}"}
            if action == "dadang"
            else {"text": "✅ Đã đăng", "callback_data": f"dadang:{material_id}"}
        )
        self.client.send_message(msg, reply_markup={"inline_keyboard": [[nguoc]]})

    # ── ADR-041: chia phần ───────────────────────────────────────────────────

    def _handle_split_ask(self, callback_id: str, material_id: int):
        """``chia:<id>`` — hỏi số phần. Chưa tính gì, chưa tốn gì."""
        self.client.answer_callback_query(callback_id, "🧩 Chia mấy phần?")
        self.client.send_message(
            f"🧩 <b>Chia video #{material_id}</b> thành mấy phần?\n"
            "Tool sẽ nghe lời thoại, chọn chỗ dừng mỗi phần sao cho người xem muốn xem tiếp, "
            "rồi đưa anh duyệt trước khi cắt.",
            reply_markup={"inline_keyboard": [[
                {"text": f"{n} phần", "callback_data": f"chian:{material_id}:{n}"} for n in (2, 3, 4)
            ]]},
        )

    def _handle_split_propose(self, callback_id: str, target: str):
        """``chian:<id>:<n>`` — tính kế hoạch ở luồng nền (Whisper ≈ 0.9× độ dài video, đo 2026-09-11)."""
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        material_id, _, n = str(target).partition(":")
        if not material_id.isdigit() or not n.isdigit():
            self.client.answer_callback_query(callback_id, "⚠️ Dữ liệu nút không hợp lệ")
            return
        material_id, n = int(material_id), int(n)

        self.client.answer_callback_query(callback_id, "🎧 Đang nghe và tính…")
        self.client.send_message(
            f"🎧 Đang nghe lời thoại #{material_id} để tính chỗ cắt {n} phần — mất khoảng bằng độ dài video (Whisper)…"
        )

        def _run():
            try:
                with SessionLocal() as db:
                    res = feature_hooks.call("viral.propose_split", db, material_id, n) or {}
                if not res.get("ok"):
                    self.client.send_message("⚠️ " + str(res.get("msg") or "Không tính được kế hoạch."))
                    return
                sheet = res.get("sheet")
                if sheet:
                    self.client.send_photo(sheet, f"🧩 Khung hình #{material_id} — để anh đối chiếu mốc.")
                self.client.send_message(
                    str(res.get("text") or res.get("msg")),
                    reply_markup={"inline_keyboard": [
                        [{"text": f"✅ Cắt {n} phần như trên", "callback_data": f"chiaok:{material_id}"}],
                        [{"text": f"🔁 Chia {m} phần" , "callback_data": f"chian:{material_id}:{m}"}
                         for m in (2, 3, 4) if m != n],
                    ]},
                )
            except Exception:
                logger.exception("[Telegram] propose_split #%s hỏng", material_id)
                self.client.send_message(f"❌ Tính kế hoạch chia #{material_id} hỏng — xem log.")

        threading.Thread(target=_run, name=f"tg-chian-{material_id}", daemon=True).start()

    def _handle_split_apply(self, callback_id: str, material_id: int):
        """``chiaok:<id>`` — tạo các phần con rồi xử lý LẦN LƯỢT ở nền (ffmpeg song song là nghẽn máy)."""
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        with SessionLocal() as db:
            res = feature_hooks.call("viral.apply_split", db, material_id) or {}
        if not res.get("ok"):
            self.client.answer_callback_query(callback_id, "⚠️ " + str(res.get("msg"))[:180])
            self.client.send_message("⚠️ " + str(res.get("msg")))
            return

        child_ids = [int(c) for c in (res.get("child_ids") or [])]
        self.client.answer_callback_query(callback_id, f"✂️ Đang cắt {len(child_ids)} phần…")
        self.client.send_message(
            f"✂️ Đã tạo {len(child_ids)} phần từ #{material_id}: "
            + ", ".join(f"#{c}" for c in child_ids)
            + "\nĐang cắt lần lượt — mỗi phần xong sẽ gửi một tin riêng."
        )

        def _run():
            for idx, cid in enumerate(child_ids, 1):
                try:
                    with SessionLocal() as db:
                        r = feature_hooks.call("viral.process_one", db, cid)
                    ok, msg = r if isinstance(r, tuple) else (True, "")
                    if not ok:
                        self.client.send_message(f"⚠️ Phần {idx}/{len(child_ids)} (#{cid}) không xử lý được: {msg}")
                except Exception:
                    logger.exception("[Telegram] process part #%s failed", cid)
                    self.client.send_message(f"❌ Phần {idx}/{len(child_ids)} (#{cid}) hỏng — xem log.")

        threading.Thread(target=_run, name=f"tg-chiaok-{material_id}", daemon=True).start()

    def _handle_add_source(self, callback_id: str, material_id: int):
        """ADR-034 + ADR-028 — biến video vừa dán thành nguồn kênh, dò channel_id từ chính nó."""
        from toolsauto.core import feature_hooks
        from toolsauto.core.database.core import SessionLocal

        with SessionLocal() as db:
            res = feature_hooks.call("viral.add_source_from_material", db, material_id) or {}
        msg = str(res.get("msg") or "")
        self.client.answer_callback_query(callback_id, ("✅ " if res.get("ok") else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if res.get("ok") else "⚠️ ") + msg)

    def _handle_page_ask(self, callback_id: str, target_id: str):
        """Hiện 5 page để gắn video, chưa xếp hàng."""
        from toolsauto.features.buffer.queue_job import _channels

        try:
            material_id = int(target_id)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        rows = []
        pair = []
        for channel in _channels():
            data = f"pg:{material_id}:{channel['id']}"
            if len(data.encode()) > 64:
                continue
            pair.append({"text": channel["name"][:30], "callback_data": data})
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        self.client.answer_callback_query(callback_id, "Chọn page")
        if not rows:
            self.client.send_message("Chưa có page Buffer.")
            return
        self.client.send_message(
            f"📄 Video #{material_id} đăng cho page nào?",
            reply_markup={"inline_keyboard": rows},
        )

    def _handle_page_set(self, callback_id: str, target_id: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import assign_page

        try:
            mid_s, channel_id = target_id.split(":", 1)
            material_id = int(mid_s)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        channel_id = channel_id.strip()
        with SessionLocal() as db:
            ok, msg = assign_page(db, material_id, channel_id)
        text = ("✅ " if ok else "⚠️ ") + msg
        markup = None
        queue_data = f"bq:{material_id}:{channel_id}"
        if ok and len(queue_data.encode()) <= 64:
            markup = {"inline_keyboard": [[{"text": "Xếp vào hàng", "callback_data": queue_data}]]}
        self.client.answer_callback_query(callback_id, text[:180])
        self.client.send_message(text, reply_markup=markup)

    def _handle_buffer_queue(self, callback_id: str, target_id: str):
        """Nút page trên tin video: xếp reup + caption AI vào hàng chờ Buffer."""
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import queue_reup

        try:
            mid_s, channel_id = target_id.split(":", 1)
            material_id = int(mid_s)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        channel_id = channel_id.strip()
        post_id = ""
        with SessionLocal() as db:
            ok, msg = queue_reup(db, material_id, channel_id)
            if ok:
                from toolsauto.constants import JobStatus
                from toolsauto.core.database.models import Job

                job = (
                    db.query(Job)
                    .filter(
                        Job.platform == "buffer",
                        Job.viral_material_id == material_id,
                        Job.target_page == channel_id,
                        Job.status == JobStatus.DONE,
                    )
                    .order_by(Job.id.desc())
                    .first()
                )
                post_id = str(getattr(job, "external_post_id", None) or "")
        from toolsauto.core.notifier.formatting import buffer_post_keyboard

        markup = buffer_post_keyboard(post_id) if post_id and post_id != "safe_mode_dry_run" else None
        self.client.answer_callback_query(callback_id, ("✅ " if ok else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if ok else "⚠️ ") + msg, reply_markup=markup)

    def _handle_schedule_ask(self, callback_id: str, target_id: str):
        from toolsauto.features.buffer.queue_job import _channels

        try:
            material_id = int(target_id)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        rows: list[list[dict]] = []
        pair: list[dict] = []
        for channel in _channels():
            data = f"hp:{material_id}:{channel['id']}"
            if len(data.encode()) > 64:
                continue
            pair.append({"text": channel["name"][:30], "callback_data": data})
            if len(pair) == 2:
                rows.append(pair)
                pair = []
        if pair:
            rows.append(pair)
        self.client.answer_callback_query(callback_id, "Chọn kênh")
        if not rows:
            self.client.send_message("Chưa có page Buffer.")
            return
        self.client.send_message(
            f"🕒 Video #{material_id} hẹn giờ cho kênh nào?",
            reply_markup={"inline_keyboard": rows},
        )

    def _handle_cancel_material(self, callback_id: str, target_id: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import cancel_material_schedule

        try:
            material_id = int(target_id)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        with SessionLocal() as db:
            ok, msg = cancel_material_schedule(db, material_id)
        self.client.answer_callback_query(callback_id, ("✅ " if ok else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if ok else "⚠️ ") + msg)

    def _handle_schedule_times(self, callback_id: str, target_id: str):
        from toolsauto.features.buffer.when import PRESETS, SAMPLE

        try:
            mid_s, channel_id = target_id.split(":", 1)
            int(mid_s)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        channel_id = channel_id.strip()
        rows = []
        for code, (label, *_rest) in PRESETS.items():
            data = f"ht:{mid_s}:{channel_id}:{code}"
            if len(data.encode()) <= 64:
                rows.append([{"text": label, "callback_data": data}])
        self.client.answer_callback_query(callback_id, "Chọn giờ")
        self.client.send_message(
            f"Chọn giờ. Giờ khác, khi đã có mã bài: /hen mã {SAMPLE}.",
            reply_markup={"inline_keyboard": rows} if rows else None,
        )

    def _handle_schedule_pick(self, callback_id: str, target_id: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import schedule_reup
        from toolsauto.features.buffer.when import preset_ts

        try:
            mid_s, rest = target_id.split(":", 1)
            channel_id, code = rest.rsplit(":", 1)
            material_id = int(mid_s)
        except ValueError:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        ts, err = preset_ts(code)
        if err or ts is None:
            self.client.answer_callback_query(callback_id, (err or "Giờ không hợp lệ")[:180])
            self.client.send_message(err or "Giờ không hợp lệ.")
            return
        with SessionLocal() as db:
            ok, msg = schedule_reup(db, material_id, channel_id.strip(), ts)
        self.client.answer_callback_query(callback_id, ("✅ " if ok else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if ok else "⚠️ ") + msg)

    def _handle_post_times(self, callback_id: str, post_id: str):
        from toolsauto.features.buffer.when import PRESETS, SAMPLE

        pid = (post_id or "").strip()
        rows = []
        for code, (label, *_rest) in PRESETS.items():
            data = f"bw{code}:{pid}"
            if pid and len(data.encode()) <= 64:
                rows.append([{"text": label, "callback_data": data}])
        huy = f"bhuy:{pid}"
        if pid and len(huy.encode()) <= 64:
            rows.append([{"text": "Hủy lịch", "callback_data": huy}])
        self.client.answer_callback_query(callback_id, "Chọn giờ")
        self.client.send_message(
            f"Đổi giờ bài này, hoặc gõ /hen {pid} {SAMPLE}.",
            reply_markup={"inline_keyboard": rows} if rows else None,
        )

    def _handle_post_preset(self, callback_id: str, action: str, post_id: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import reschedule_by_post
        from toolsauto.features.buffer.when import PRESETS, preset_ts

        code = action[2:] if action.startswith("bw") else ""
        if code not in PRESETS:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        ts, err = preset_ts(code)
        if err or ts is None:
            self.client.answer_callback_query(callback_id, (err or "Giờ không hợp lệ")[:180])
            self.client.send_message(err or "Giờ không hợp lệ.")
            return
        with SessionLocal() as db:
            ok, msg = reschedule_by_post(db, post_id, ts)
        self.client.answer_callback_query(callback_id, ("✅ " if ok else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if ok else "⚠️ ") + msg)

    def _handle_cancel_ask(self, callback_id: str, post_id: str):
        pid = (post_id or "").strip()
        data = f"bhok:{pid}"
        if not pid or len(data.encode()) > 64:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        self.client.answer_callback_query(callback_id, "Xác nhận hủy")
        self.client.send_message(
            "Hủy lịch bài này? Bài sẽ không tự đăng.",
            reply_markup={"inline_keyboard": [[{"text": "Hủy lịch", "callback_data": data}]]},
        )

    def _handle_cancel_do(self, callback_id: str, post_id: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import cancel_schedule

        with SessionLocal() as db:
            ok, msg = cancel_schedule(db, post_id)
        self.client.answer_callback_query(callback_id, ("✅ " if ok else "⚠️ ") + msg[:180])
        self.client.send_message(("✅ " if ok else "⚠️ ") + msg)

    def _handle_buffer_channel(self, callback_id: str, channel_id: str):
        from toolsauto.features.buffer.client import BufferError
        from toolsauto.features.telegram_bot.command_handler import send_long_message

        from toolsauto.features.buffer.manager import get_buffer_manager

        try:
            client = get_buffer_manager().get_client_for_channel(channel_id)
            if client is None:
                self.client.answer_callback_query(callback_id, "Kênh chưa gắn với key đang mở.")
                return
            text = client.insights_channel(channel_id)
        except BufferError as exc:
            self.client.answer_callback_query(callback_id, str(exc)[:180])
            return
        self.client.answer_callback_query(callback_id, "Kênh")
        send_long_message(self.client, text)

    def _handle_buffer_post(self, callback_id: str, action: str, post_id: str):
        """Nút trên bài Buffer: đăng ngay, chi tiết, xếp lại, nháp, nhân bản, xóa."""
        from toolsauto.features.buffer.client import BufferError, _ict_when

        pid = (post_id or "").strip()
        if not pid:
            self.client.answer_callback_query(callback_id, "Nút không hợp lệ")
            return
        if action == "bmore":
            self.client.answer_callback_query(callback_id, "Thêm")
            self.client.send_message(
                "Thao tác thêm",
                reply_markup={
                    "inline_keyboard": [
                        [
                            {"text": "Lên đầu", "callback_data": f"btop:{pid}"},
                            {"text": "Xuống cuối", "callback_data": f"bbot:{pid}"},
                        ],
                        [
                            {"text": "Nháp", "callback_data": f"bdrf:{pid}"},
                            {"text": "Nhân bản", "callback_data": f"bdup:{pid}"},
                        ],
                        [{"text": "Xóa", "callback_data": f"bdel:{pid}"}],
                    ]
                },
            )
            return
        if action == "bdel":
            self.client.answer_callback_query(callback_id, "Xác nhận xóa")
            self.client.send_message(
                "Xóa bài này khỏi Buffer?",
                reply_markup={"inline_keyboard": [[{"text": "🗑 Xóa hẳn", "callback_data": f"bdyes:{pid}"}]]},
            )
            return
        from toolsauto.features.buffer.manager import get_buffer_manager

        mgr = get_buffer_manager()
        if not mgr.has_keys():
            self.client.answer_callback_query(callback_id, "Chưa có khóa Buffer")
            return
        client = mgr.get_client_for_post(pid)
        changed: dict | None = None  # bài Buffer trả về khi nút có đổi bài: phải ghi lại vào DB
        try:
            if action == "bnow":
                changed = outcome = client.publish_now(pid)
                link = str(outcome.get("externalLink") or "").strip()
                if link or outcome.get("sentAt"):
                    msg = "Bài này đã lên Facebook." + (f"\n{link}" if link else "")
                else:
                    msg = "Đã gửi đăng lại. Buffer đang đẩy bài lên Facebook."
            elif action == "bdrf":
                client.edit_post(pid, save_to_draft=True)
                changed = {}
                msg = "Đã chuyển bài sang nháp. Bài không tự đăng nữa."
            elif action == "btop":
                changed = moved = client.move_post(pid, "top")
                msg = f"Đã đưa lên đầu hàng. Slot {_ict_when(moved.get('dueAt'))}."
            elif action == "bbot":
                changed = moved = client.move_post(pid, "bottom")
                msg = f"Đã đưa xuống cuối hàng. Slot {_ict_when(moved.get('dueAt'))}."
            elif action == "bdup":
                changed = created = client.duplicate_post(pid)
                msg = f"Đã nhân bản vào hàng chờ. Slot {_ict_when(created.get('dueAt'))}."
            elif action == "bdyes":
                client.delete_post(pid)
                changed = {}
                msg = "Đã xóa bài khỏi Buffer."
            elif action == "binf":
                from toolsauto.features.buffer.client import describe_post

                msg = describe_post(client.post_detail(pid))
            else:
                msg = "Nút không hợp lệ."
        except BufferError as exc:
            msg = str(exc)
        if changed is not None:
            self._note_post_action(action, pid, changed)
        self.client.answer_callback_query(callback_id, msg[:180])
        self.client.send_message(msg)

    @staticmethod
    def _note_post_action(action: str, post_id: str, post: dict) -> None:
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.features.buffer.queue_job import note_post_action

        try:
            with SessionLocal() as db:
                note_post_action(db, action, post_id, post)
        except Exception:
            # Buffer đã đổi xong: vẫn phải trả lời chủ bot, không ném để poller chạy lại cùng nút.
            logger.exception("[Telegram] nut %s bai %s: khong ghi duoc vao DB", action, post_id)

    def _handle_approve(self, callback_id: str, job_id: int, message_id: int, user_name: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core.database.models import Job
        from toolsauto.core.queue.job import JobService
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job or job.status != JobStatus.DRAFT:
                self.client.answer_callback_query(callback_id, "❌ Job không hợp lệ")
                return
            job.status = JobStatus.PENDING
            job.is_approved = True
            db.commit()
            JobService._log_event(db, job_id, "INFO", f"Approved by {user_name}")
        self.client.answer_callback_query(callback_id, f"✅ Job #{job_id} approved")
        self.client.edit_message_reply_markup(message_id, reply_markup=None)
        self.client.send_message(f"✅ Approved Job #{job_id} by {user_name}")

    def _handle_cancel(self, callback_id: str, job_id: int, message_id: int, user_name: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core.database.models import Job
        from toolsauto.core.queue.job import JobService
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job or job.status not in (JobStatus.DRAFT, JobStatus.PENDING):
                self.client.answer_callback_query(callback_id, "❌ Không thể hủy Job này")
                return
            job.status = JobStatus.CANCELLED
            db.commit()
            JobService._log_event(db, job_id, "INFO", f"Cancelled by {user_name}")
        self.client.answer_callback_query(callback_id, f"❌ Job #{job_id} cancelled")
        self.client.edit_message_reply_markup(message_id, reply_markup=None)
        self.client.send_message(f"❌ Cancelled Job #{job_id} by {user_name}")

    def _handle_style(self, callback_id: str, action: str, job_id: int, message_id: int, user_name: str):
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core.database.models import Job
        from toolsauto.core.notifier.service import NotifierService
        style = action.split("_")[1]
        with SessionLocal() as db:
            job = db.query(Job).filter(Job.id == job_id).first()
            if not job or job.status != JobStatus.AWAITING_STYLE:
                self.client.answer_callback_query(callback_id, "❌ Sai trạng thái")
                return
            if style == "skip":
                job.status = JobStatus.DRAFT
                if job.caption: job.caption = job.caption.replace("[AI_GENERATE]", "").strip()
                db.commit()
                NotifierService.notify_draft_ready(job)
            else:
                job.ai_style = style
                job.status = JobStatus.DRAFT
                db.commit()
        self.client.answer_callback_query(callback_id, f"✅ Style: {style}")
        self.client.edit_message_reply_markup(message_id, reply_markup=None)

    def _handle_donrac_callback(self, callback_id: str, target: str):
        self.client.answer_callback_query(callback_id, "🧹 Đang dọn rác...")
        self.client.send_message("⏳ Đang tiến hành dọn rác toàn hệ thống…")

        def _run():
            from toolsauto.features.maintenance.storage_cleanup_service import StorageCleanupService

            try:
                res = StorageCleanupService.run_all(retention_days=7)
                mb = res.reclaimed_bytes / (1024 * 1024)
                err_msg = f"\n⚠️ Lưu ý: {len(res.errors)} lỗi nhỏ" if res.errors else ""
                self.client.send_message(
                    f"✅ <b>Dọn rác hoàn tất!</b>\n━━━━━━━━━━━━━━━━━━\n"
                    f"💾 Đã giải phóng: <b>{mb:.1f} MB</b> ({res.reclaimed_bytes:,} bytes){err_msg}\n"
                    f"🛡️ Profile & Cookies: 100% nguyên vẹn an toàn."
                )
            except Exception as exc:
                logger.exception("[Telegram] callback donrac failed")
                self.client.send_message(f"❌ Dọn rác thất bại: {str(exc)[:150]}")

        threading.Thread(target=_run, name="tg-donrac-cb", daemon=True).start()
