import socket
import threading
import tkinter as tk
from tkinter import scrolledtext, simpledialog, END, font
import time
from typing import Dict, Optional

# --- הגדרות חיבור ---
HOST = '127.0.0.1'
PORT = 65432
BUFFER_SIZE = 1024


# --- מחלקה לחלון שיחה פרטית ---

class PrivateChatWindow(tk.Toplevel):
    """חלון ייעודי לשיחה פרטית עם משתמש ספציפי."""

    def __init__(self, master, partner_name: str, client_gui):
        super().__init__(master)
        self.partner_name = partner_name  # שם המשתמש איתו מדברים
        self.client_gui = client_gui  # הפניה לממשק הלקוח הראשי
        self.title(f"שיחה עם {partner_name}")
        self.geometry("400x350")

        # הגדרת רשת (Grid) רספונסיבית
        self.grid_rowconfigure(0, weight=1)
        self.grid_columnconfigure(0, weight=1)

        self.protocol("WM_DELETE_WINDOW", self.on_closing)

        # 1. אזור הצגת ההודעות (Log Area)
        log_frame = tk.Frame(self)
        log_frame.grid(row=0, column=0, sticky="NSEW", padx=5, pady=(5, 0))
        log_frame.grid_rowconfigure(0, weight=1)
        log_frame.grid_columnconfigure(0, weight=1)

        self.chat_log = scrolledtext.ScrolledText(log_frame, state='disabled', wrap=tk.WORD, bg='#f0f0f0')
        self.chat_log.grid(row=0, column=0, sticky="NSEW")

        # הגדרת צבעים להודעות (שליחה/קבלה)
        self.chat_log.tag_config('sent', foreground='darkgreen', font=('Arial', 9, 'bold'))
        self.chat_log.tag_config('received', foreground='blue')
        self.chat_log.tag_config('status', foreground='gray')

        # 2. אזור הזנת טקסט (Input Area)
        input_frame = tk.Frame(self)
        input_frame.grid(row=1, column=0, sticky="EW", padx=5, pady=5)
        input_frame.grid_columnconfigure(0, weight=1)

        # תיבת טקסט רב-שורתית
        self.msg_entry = tk.Text(input_frame, height=3, wrap=tk.WORD)
        self.msg_entry.grid(row=0, column=0, sticky="EW")

        # קיצורי מקלדת לשליחה: Shift+Enter או Ctrl+Enter
        self.msg_entry.bind('<Shift-Return>', self.send_message_event)
        self.msg_entry.bind('<Control-Return>', self.send_message_event)

        # כפתור שליחה
        tk.Button(input_frame, text="שלח", command=self.send_message).grid(
            row=0, column=1, sticky="E", padx=(5, 0), ipady=5
        )

        self.msg_entry.focus_set()
        self.display_message("--- חלון שיחה נפתח. שלח הודעה! ---", is_status=True)

    def send_message_event(self, event):
        """טיפול באירוע לחיצה על המקלדת לשליחה."""
        self.send_message()
        return "break"  # מונע ירידת שורה מיותרת בתיבה

    def display_message(self, sender: str, content: Optional[str] = None, is_status: bool = False):
        """מציג הודעה בחלון השיחה הפרטי."""
        self.chat_log.config(state='normal')

        if is_status:
            full_content = f"[{time.strftime('%H:%M:%S')}] {sender}"
            self.chat_log.insert(tk.END, full_content + "\n", 'status')
        else:
            tag = 'sent' if sender == self.client_gui.my_name else 'received'
            full_content = f"[{time.strftime('%H:%M:%S')}] <{sender}>: {content}"
            self.chat_log.insert(tk.END, full_content + "\n", tag)

        self.chat_log.see(tk.END)
        self.chat_log.config(state='disabled')

    def send_message(self):
        """שולח את ההודעה לשרת לפי הפרוטוקול שנקבע."""
        message = self.msg_entry.get("1.0", 'end-1c').strip()

        if not message: return

        if not self.client_gui.is_connected:
            self.display_message("שגיאה: לא מחובר לשרת.", is_status=True)
            return

        # מבנה הפרוטוקול: MSG:RecipientName:Content
        full_protocol_msg = f"MSG:{self.partner_name}:{message}"

        try:
            # שליחה דרך הסוקט הראשי של הלקוח
            self.client_gui.client_socket.sendall(full_protocol_msg.encode('utf-8'))
            self.display_message(self.client_gui.my_name, message)  # הצגה עצמית בחלון
            self.msg_entry.delete("1.0", tk.END)  # ניקוי תיבת הטקסט
        except Exception as e:
            self.client_gui.display_message(f"כשל בשליחה ל-{self.partner_name}: {e}", is_error=True)

    def on_closing(self):
        """סגירת חלון השיחה וניקוי המצביע שלו מהמילון."""
        if self.partner_name in self.client_gui.private_chats:
            del self.client_gui.private_chats[self.partner_name]
        self.destroy()


# --- מחלקה לממשק הראשי של הלקוח ---

class ChatClientGUI(tk.Tk):
    """החלון הראשי של האפליקציה - ניהול חיבור ורשימת משתמשים."""

    def __init__(self):
        super().__init__()
        self.title("P2P Chat Client")
        self.geometry("650x550")

        self.client_socket = None
        self.is_connected = False
        self.my_name = ""
        # מילון לשמירת חלונות שיחה פתוחים: {שם_משתמש: אובייקט_חלון}
        self.private_chats: Dict[str, PrivateChatWindow] = {}

        self.create_widgets()
        self.protocol("WM_DELETE_WINDOW", self.on_closing)

    def create_widgets(self):
        """יצירת אלמנטים גרפיים."""
        bold_font = font.Font(family="Segoe UI", size=10, weight="bold")
        regular_font = font.Font(family="Segoe UI", size=10)

        main_container = tk.Frame(self, bg='#ffffff')
        main_container.pack(fill=tk.BOTH, expand=True)

        # סרגל צד: רשימת משתמשים מחוברים
        sidebar = tk.Frame(main_container, width=200, bg='#f8f9fa', padx=10, pady=10)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)

        tk.Label(sidebar, text="משתמשים מחוברים", font=bold_font, bg='#f8f9fa', fg='#6c757d').pack(anchor=tk.W,
                                                                                                   pady=(0, 10))

        self.user_listbox = tk.Listbox(sidebar, font=regular_font, bd=0, highlightthickness=1)
        self.user_listbox.pack(fill=tk.BOTH, expand=True)
        # לחיצה כפולה על שם ברשימה פותחת חלון שיחה
        self.user_listbox.bind('<Double-Button-1>', self.open_chat_from_list)

        # אזור הודעות מערכת וסטטוס
        content = tk.Frame(main_container, bg='white', padx=10, pady=10)
        content.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)

        tk.Label(content, text="סטטוס מערכת", font=bold_font, bg='white', fg='#6c757d').pack(anchor=tk.W, pady=(0, 10))

        self.status_log = scrolledtext.ScrolledText(content, state='disabled', font=regular_font, bg='#fcfcfc')
        self.status_log.pack(fill=tk.BOTH, expand=True)

        # סרגל כפתורי חיבור/ניתוק בתחתית
        control_bar = tk.Frame(self, bg='#ffffff', borderwidth=1, relief="ridge", padx=10, pady=10)
        control_bar.pack(side=tk.BOTTOM, fill=tk.X)

        self.status_label = tk.Label(control_bar, text="● מנותק", fg='#dc3545', font=bold_font, bg='white')
        self.status_label.pack(side=tk.LEFT)

        self.disconnect_button = tk.Button(control_bar, text="התנתק", command=self.disconnect_action,
                                           state=tk.DISABLED, bg='#dc3545', fg='white', padx=10)
        self.disconnect_button.pack(side=tk.RIGHT, padx=5)

        self.connect_button = tk.Button(control_bar, text="התחבר לשרת", command=self.connect_action,
                                        bg='#007bff', fg='white', padx=10)
        self.connect_button.pack(side=tk.RIGHT, padx=5)

    def open_chat_from_list(self, event):
        """מזהה איזה משתמש נבחר מהרשימה ופותח לו חלון."""
        try:
            selected_index = self.user_listbox.curselection()[0]
            display_name = self.user_listbox.get(selected_index)
            partner_name = display_name.replace("👤", "").strip()

            if partner_name == self.my_name or "online" in partner_name: return
            self.open_private_chat(partner_name)
        except IndexError:
            pass

    def open_private_chat(self, partner_name: str, initial_content: Optional[str] = None,
                          sender_name: Optional[str] = None):
        """יוצר חלון שיחה חדש או מעביר פוקוס לחלון קיים."""
        if partner_name not in self.private_chats or not self.private_chats[partner_name].winfo_exists():
            chat_window = PrivateChatWindow(self, partner_name, self)
            self.private_chats[partner_name] = chat_window

        self.private_chats[partner_name].lift()

        # אם קיבלנו הודעה ראשונה ממשתמש, נציג אותה מיד עם פתיחת החלון
        if initial_content:
            window = self.private_chats[partner_name]
            window.after(10, window.display_message, sender_name, initial_content)

    def update_user_list(self, user_list_string: str):
        """מעדכן את רשימת המשתמשים הגרפית לפי המידע מהשרת."""
        new_users = [user for user in user_list_string.split(',') if user and user != self.my_name]
        self.user_listbox.delete(0, tk.END)

        if not new_users:
            self.user_listbox.insert(tk.END, " אין משתמשים אחרים.")
        else:
            for user in new_users:
                self.user_listbox.insert(tk.END, f" 👤 {user}")

    def display_message(self, message: str, is_status: bool = False, is_error: bool = False):
        """פונקציה בטוחה לעדכון לוג המערכת (Thread-safe)."""
        self.after(0, self._update_log_area, message, is_status, is_error)

    def _update_log_area(self, message: str, is_status: bool, is_error: bool):
        self.status_log.config(state='normal')
        self.status_log.insert(tk.END, message + "\n")
        self.status_log.see(tk.END)
        self.status_log.config(state='disabled')

    def connect_action(self):
        """מבצע את תהליך החיבור לשרת (כולל בחירת שם)."""
        if self.is_connected: return
        self.my_name = simpledialog.askstring("שם משתמש", "אנא בחר שם לצ'אט:")
        if not self.my_name: return

        try:
            self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.client_socket.connect((HOST, PORT))
            self.is_connected = True

            # שליחת השם לשרת מיד עם החיבור
            self.client_socket.sendall(self.my_name.encode('utf-8'))
            self.display_message(f"--- מחובר כ: {self.my_name} ---", is_status=True)

            # הפעלת תהליכון האזנה להודעות מהשרת
            threading.Thread(target=self.listen_for_messages, daemon=True).start()

            self.connect_button.config(state=tk.DISABLED)
            self.disconnect_button.config(state=tk.NORMAL)
            self.status_label.config(text=f"סטטוס: מחובר כ-{self.my_name}", fg='green')

        except Exception as e:
            self.display_message(f"שגיאת חיבור: {e}", is_error=True)
            self.is_connected = False

    def listen_for_messages(self):
        """לולאת האזנה שרצה ברקע ומנתבת הודעות נכנסות מהשרת."""
        while self.is_connected:
            try:
                data = self.client_socket.recv(BUFFER_SIZE)
                if not data:
                    self.display_message("--- השרת התנתק. ---", is_status=True)
                    self.disconnect()
                    break

                message = data.decode('utf-8').strip()

                # טיפול בפרוטוקול רשימת משתמשים
                if message.startswith("__USERS__"):
                    user_list_string = message.split(':', 1)[1]
                    self.after(0, self.update_user_list, user_list_string)

                # טיפול בפרוטוקול הודעה פרטית נכנסת
                elif message.startswith("__PRIVATE__"):
                    parts = message.split(':', 2)
                    sender_name, content = parts[1], parts[2]
                    self.after(0, self.open_private_chat, sender_name, content, sender_name)

                else:
                    self.display_message(message, is_status=True)

            except Exception:
                if self.is_connected: self.disconnect()
                break

    def disconnect(self):
        """סגירה מסודרת של החיבור וכל החלונות הפתוחים."""
        if not self.is_connected: return
        self.is_connected = False
        try:
            self.client_socket.close()
        except:
            pass

        # סגירת כל חלונות השיחה הפרטיים
        for window in list(self.private_chats.values()):
            window.destroy()
        self.private_chats = {}

        self.connect_button.config(state=tk.NORMAL)
        self.disconnect_button.config(state=tk.DISABLED)
        self.status_label.config(text="● מנותק", fg='red')
        self.user_listbox.delete(0, END)

    def disconnect_action(self):
        self.display_message("--- מתנתק... ---", is_status=True)
        self.disconnect()

    def on_closing(self):
        self.disconnect()
        self.destroy()


if __name__ == "__main__":
    app = ChatClientGUI()
    app.mainloop()