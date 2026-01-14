import socket
import threading
import tkinter as tk
from tkinter import scrolledtext, messagebox, font
import time
from threading import Lock

# --- הגדרות שרת ---
HOST = '127.0.0.1'  # כתובת ה-IP המקומית (localhost)
PORT = 65432        # הפורט עליו השרת מאזין
CLIENTS = {}        # בסיס הנתונים בזיכרון: מילון הממפה בין שם משתמש לאובייקט הסוקט שלו
CLIENTS_LOCK = Lock() # מנעול למניעת התנגשויות בעת גישה למילון ממספר תהליכונים במקביל


def get_active_names(current_name=None):
    """מחזיר מחרוזת של כל שמות המשתמשים המחוברים (מלבד המשתמש הנוכחי)"""
    with CLIENTS_LOCK:
        names = [name for name in CLIENTS if name != current_name]
        return ",".join(names)


def broadcast_message(message, sender_conn=None):
    """שולח הודעה לכל הלקוחות המחוברים (משמש לעדכוני רשימת משתמשים)"""
    with CLIENTS_LOCK:
        clients_to_remove = []
        for client_name, client_conn in list(CLIENTS.items()):
            if client_conn != sender_conn:
                try:
                    client_conn.sendall(message.encode('utf-8'))
                except Exception:
                    clients_to_remove.append(client_name)

        # ניקוי לקוחות שהתנתקו ולא הצלחנו לשלוח להם הודעה
        for client_name in clients_to_remove:
            if client_name in CLIENTS:
                try:
                    CLIENTS[client_name].close()
                except:
                    pass
                del CLIENTS[client_name]


def handle_client(conn, addr, server_gui):
    """פונקציה המטפלת בכל לקוח בנפרד (רצה ב-Thread נפרד)"""
    client_name = None
    try:
        # קבלת שם המשתמש מהלקוח מיד עם החיבור
        name_data = conn.recv(1024)
        if not name_data: return
        name = name_data.decode("utf-8").strip()

        # בדיקה אם השם כבר תפוס בבסיס הנתונים
        with CLIENTS_LOCK:
            if name in CLIENTS:
                conn.sendall("Name already taken. Disconnecting.".encode('utf-8'))
                return
            client_name = name
            CLIENTS[client_name] = conn # הוספה לבסיס הנתונים

        # עדכון ממשק השרת
        server_gui.log_message(f"{client_name} connected.", tag='join')
        server_gui.update_ui_state()
        conn.sendall(f"Welcome, {client_name}!\n".encode('utf-8'))

        # שליחת רשימת משתמשים מעודכנת לכולם
        broadcast_message(f"__USERS__:{get_active_names()}")

        while True:
            # האזנה להודעות נכנסות מהלקוח
            data = conn.recv(1024)
            if not data: break
            decoded_data = data.decode('utf-8').strip()

            # פרוטוקול הודעה פרטית: MSG:Recipient:Content
            if decoded_data.startswith("MSG:"):
                parts = decoded_data.split(':', 2)
                if len(parts) < 3: continue
                target_name, content = parts[1], parts[2]

                # חיפוש היעד בבסיס הנתונים
                with CLIENTS_LOCK:
                    recipient_conn = CLIENTS.get(target_name)

                # ניתוב ההודעה ליעד
                if recipient_conn:
                    forwarded_message = f"__PRIVATE__:{client_name}:{content}\n"
                    recipient_conn.sendall(forwarded_message.encode('utf-8'))
                else:
                    conn.sendall(f"--- Error: User {target_name} is offline. ---".encode('utf-8'))

    except Exception:
        pass
    finally:
        # טיפול בניתוק לקוח: הסרה מבסיס הנתונים ועדכון כולם
        if client_name:
            with CLIENTS_LOCK:
                if client_name in CLIENTS: del CLIENTS[client_name]
            server_gui.log_message(f"{client_name} disconnected.", tag='left')
            server_gui.update_ui_state()
            broadcast_message(f"__USERS__:{get_active_names()}")
        try:
            conn.close()
        except:
            pass


def run_server(server_socket, server_gui):
    """הלוגיקה המרכזית של השרת - קבלת חיבורים חדשים"""
    try:
        server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        server_socket.bind((HOST, PORT))
        server_socket.listen(5)
        server_gui.log_message(f"*** Server listening on {HOST}:{PORT} ***")

        while server_gui.is_running:
            server_socket.settimeout(0.5) # מאפשר בדיקה תקופתית אם השרת הופסק
            try:
                conn, addr = server_socket.accept()
                # פתיחת תהליכון חדש לכל לקוח שמתחבר
                threading.Thread(target=handle_client, args=(conn, addr, server_gui), daemon=True).start()
            except socket.timeout:
                continue
            except:
                break
    except Exception as e:
        if server_gui.is_running:
            server_gui.log_message(f"Fatal Server Error: {e}", tag='error')
    finally:
        # סגירת כל החיבורים בבסיס הנתונים בעת כיבוי השרת
        with CLIENTS_LOCK:
            for conn in CLIENTS.values():
                try:
                    conn.close()
                except:
                    pass
            CLIENTS.clear()
        try:
            server_socket.close()
        except:
            pass
        server_gui.after(0, server_gui._update_ui_on_stop)


class ServerGUI(tk.Tk):
    """מחלקה לניהול הממשק הגרפי של השרת"""
    def __init__(self):
        super().__init__()
        self.title("P2P Router Server Monitor")
        self.geometry("700x500")
        self.server_socket = None
        self.is_running = False
        self.create_widgets()

    def create_widgets(self):
        # הגדרות עיצוב ופונטים
        header_font = font.Font(family="Segoe UI", size=12, weight="bold")
        label_font = font.Font(family="Segoe UI", size=10, weight="bold")
        log_font = font.Font(family="Consolas", size=9)

        # לוח בקרה עליון (Dashboard)
        dashboard = tk.Frame(self, bg="#2c3e50", height=70)
        dashboard.pack(side=tk.TOP, fill=tk.X)
        dashboard.pack_propagate(False)

        self.lbl_status = tk.Label(dashboard, text="● SERVER OFFLINE", fg="#e74c3c", bg="#2c3e50", font=header_font)
        self.lbl_status.pack(side=tk.LEFT, padx=20)

        self.lbl_count = tk.Label(dashboard, text="USERS ONLINE: 0", fg="white", bg="#2c3e50", font=header_font)
        self.lbl_count.pack(side=tk.RIGHT, padx=20)

        # אזור התצוגה המרכזי
        main_area = tk.Frame(self, bg="#f4f7f6")
        main_area.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # צד שמאל: רשימת משתמשים מחוברים
        sidebar = tk.Frame(main_area, bg="#f4f7f6", width=200)
        sidebar.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        tk.Label(sidebar, text="CONNECTED CLIENTS", font=label_font, bg="#f4f7f6", fg="#7f8c8d").pack(anchor=tk.W)

        self.client_listbox = tk.Listbox(sidebar, bd=0, font=("Segoe UI", 10))
        self.client_listbox.pack(fill=tk.BOTH, expand=True)

        # צד ימין: לוג פעילות השרת
        log_panel = tk.Frame(main_area, bg="#f4f7f6")
        log_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self.log_area = scrolledtext.ScrolledText(log_panel, font=log_font, state='disabled', bg="#ffffff")
        self.log_area.pack(fill=tk.BOTH, expand=True)

        # צבעים ללוגים
        self.log_area.tag_config('join', foreground='#27ae60', font=(log_font.actual('family'), 9, 'bold'))
        self.log_area.tag_config('left', foreground='#e67e22')
        self.log_area.tag_config('error', foreground='#c0392b')

        # כפתורי שליטה בתחתית
        controls = tk.Frame(self, bg="#ffffff", height=60, bd=1, relief="ridge")
        controls.pack(side=tk.BOTTOM, fill=tk.X)

        self.btn_stop = tk.Button(controls, text="STOP SERVER", command=self.stop_server_action, bg="#e74c3c",
                                  fg="white", state=tk.DISABLED, padx=20)
        self.btn_stop.pack(side=tk.RIGHT, padx=15, pady=10)

        self.btn_start = tk.Button(controls, text="START SERVER", command=self.start_server_action, bg="#2ecc71",
                                   fg="white", padx=20)
        self.btn_start.pack(side=tk.RIGHT, pady=10)

    def log_message(self, message, tag=None):
        """הוספת הודעה ללוג בצורה בטוחה מהתהליכון"""
        self.after(0, self._update_log_area, f"[{time.strftime('%H:%M:%S')}] {message}\n", tag)

    def _update_log_area(self, full_message, tag):
        self.log_area.config(state='normal')
        self.log_area.insert(tk.END, full_message, tag)
        self.log_area.see(tk.END)
        self.log_area.config(state='disabled')

    def update_ui_state(self):
        """מעדכן את כמות המשתמשים והרשימה בממשק (שליפה מבסיס הנתונים)"""
        with CLIENTS_LOCK:
            count = len(CLIENTS)
            names = list(CLIENTS.keys())
        self.after(0, lambda: self._apply_ui_updates(count, names))

    def _apply_ui_updates(self, count, names):
        self.lbl_count.config(text=f"USERS ONLINE: {count}")
        self.client_listbox.delete(0, tk.END)
        for name in names:
            self.client_listbox.insert(tk.END, f"👤 {name}")

    def start_server_action(self):
        """מפעיל את הסוקט ומתחיל להאזין"""
        if self.is_running: return
        self.is_running = True
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        threading.Thread(target=run_server, args=(self.server_socket, self), daemon=True).start()

        self.btn_start.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)
        self.lbl_status.config(text="● SERVER RUNNING", fg="#2ecc71")

    def stop_server_action(self):
        """מפסיק את השרת וסוגר את כל החיבורים"""
        self.is_running = False
        if self.server_socket:
            try:
                self.server_socket.close()
            except:
                pass
        self.log_message("Server stopping...", tag='error')

    def _update_ui_on_stop(self):
        """מעדכן את הממשק למצב כבוי"""
        self.btn_start.config(state=tk.NORMAL)
        self.btn_stop.config(state=tk.DISABLED)
        self.lbl_status.config(text="● SERVER OFFLINE", fg="#e74c3c")
        self.lbl_count.config(text="USERS ONLINE: 0")
        self.client_listbox.delete(0, tk.END)

    def on_closing(self):
        """נקרא בעת סגירת החלון ב-X"""
        self.stop_server_action()
        self.destroy()


if __name__ == "__main__":
    app = ServerGUI()
    app.protocol("WM_DELETE_WINDOW", app.on_closing)
    app.mainloop()