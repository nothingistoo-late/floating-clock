"""
Tới giờ thì nhắc: hết đếm ngược, hết phiên Pomodoro, báo thức, giờ tan làm, uống nước.
Mỗi lần nhắc = chuông + hộp thoại, kèm thông báo Windows nếu người dùng bật (để xem lại trong Trung tâm thông báo).
"""
from app.messages import ALERT_MESSAGES
from app.services.alarm_scheduler import TargetTimeWatcher, WaterReminder
from app.services.sound_service import sound_mgr
from app.ui.dialogs.alert_dialog import AlertNotificationDialog
from app.ui.dialogs.hydration_dialog import HydrationReminderDialog


class Alerts:
    def __init__(self, app):
        self.app = app
        self.target = TargetTimeWatcher(app.config)
        self.water = WaterReminder(app.config)
        self._timer_dialog = None

    # ---------------- Kiểm tra ----------------
    def check_schedule(self, now):
        """Mỗi giây: báo thức, mốc giờ mục tiêu / tan làm, uống nước."""
        due, changed = self.app.alarms.pop_due(now)
        for alarm in due:
            self._alarm(alarm)
        reached = self.target.check(now)
        if reached:
            time_str, label, target_changed = reached
            changed = changed or target_changed
            sound_mgr.play_alarm_loop("Đã đến giờ mục tiêu!")
            self._show("target_reached_title", "target_reached_body", time_str=time_str, label=label)
        # Chưa tắt lời nhắc uống nước cũ thì không mở chồng thêm
        if self.app.dialogs.get("water") is None and self.water.due():
            sound_mgr.play_water_chime()
            self.app.dialogs.open("water", lambda: HydrationReminderDialog(self.app.root), stack=False)
            self._notify(ALERT_MESSAGES["hydration_header"], ALERT_MESSAGES["hydration_body"])
        if changed:
            self.app.save_config()

    def tick_countdowns(self):
        """Mỗi nhịp: Đếm ngược / Pomodoro vẫn chạy dù đang xem chế độ khác."""
        if self.app.timer.tick():
            self._timer_finished()
        if self.app.pomodoro.tick():
            self._pomodoro_stage_finished()

    # ---------------- Hiện lời nhắc ----------------
    def _notify(self, title, body):
        if self.app.config.get("windows_notify", False) and self.app.tray is not None:
            self.app.tray.notify(title, body)

    def _show(self, title_key, body_key, on_dismiss=None, on_snooze=None, on_restart=None, **values):
        title, body = ALERT_MESSAGES[title_key].format(**values), ALERT_MESSAGES[body_key].format(**values)
        after_close = self.app.dialogs.after_close
        dialog = AlertNotificationDialog(
            self.app.root, title, body,
            on_dismiss=after_close(*filter(None, [on_dismiss])),
            on_snooze=after_close(on_snooze) if on_snooze else None,
            on_restart=after_close(on_restart) if on_restart else None,
        )
        self._notify(title, body)
        return dialog

    def close_timer_alert(self):
        """Chạy lại đếm ngược từ chỗ khác lúc hộp thoại hết giờ còn mở → đóng hộp thoại, tắt chuông."""
        dialog, self._timer_dialog = self._timer_dialog, None
        if dialog is not None and dialog.winfo_exists():
            sound_mgr.stop_alarm()
            dialog.destroy()

    def _timer_finished(self):
        self.close_timer_alert()
        sound_mgr.play_alarm_loop("Hết giờ đếm ngược!")
        self._timer_dialog = self._show("timer_finished_title", "timer_finished_body", on_restart=self.app.start_timer)

    def _pomodoro_stage_finished(self):
        pomo = self.app.pomodoro
        if pomo.stage == "work":        # tick() đã chuyển sang giai đoạn kế: vừa nghỉ xong
            title, body = "pomo_break_complete_title", "pomo_break_complete_body"
        else:
            title = "pomo_work_complete_title"
            body = "pomo_long_break_body" if pomo.stage == "long_break" else "pomo_short_break_body"
        sound_mgr.play_pomo_break()
        generation = pomo.generation
        self._show(title, body, on_dismiss=lambda: self._resume_pomodoro(generation),
                   minutes=pomo.stage_seconds() // 60, cycle=pomo.cycle_count)

    def _resume_pomodoro(self, generation):
        self.app.pomodoro.resume_after_alert(generation)
        self.app.wake()

    def _alarm(self, alarm):
        label = alarm.get("label", "Báo thức")
        sound_mgr.play_alarm_loop(label)

        def snooze():
            self.app.alarms.snooze(alarm)
            self.app.save_config()

        self._show("alarm_title", "alarm_body", on_snooze=snooze, time_str=alarm.get("time", ""), label=label)
