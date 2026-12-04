"""
Hydration and Posture Reminder Dialog
"""
from app.messages import ALERT_MESSAGES
from app.ui.widgets import RoundedButton, ThemedDialog, label


class HydrationReminderDialog(ThemedDialog):
    def __init__(self, master):
        super().__init__(master, ALERT_MESSAGES["hydration_title"], width=380)
        for key in ("<Return>", "<space>"):
            self.bind(key, lambda e: self.close())
        self.show()

    def build(self, body):
        label(body, ALERT_MESSAGES["hydration_header"], size=16, weight="bold", kind="display").pack(anchor="w")
        label(body, ALERT_MESSAGES["hydration_body"], size=11, color="text2", wraplength=330, justify="left").pack(anchor="w", pady=(8, 0))
        foot = self.footer()
        RoundedButton(foot, ALERT_MESSAGES["hydration_btn"], command=self.close, variant="primary", height=38).pack(side="right")
