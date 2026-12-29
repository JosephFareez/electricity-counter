import os
import sys
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk
import pandas as pd

try:
    import winsound
except ImportError:
    winsound = None


DEFAULT_DIFF_THRESHOLD = 350.0


def resource_path(relative_path):
    """Resolve asset path for both source runs and PyInstaller onefile bundles."""
    base_path = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base_path, relative_path)


def apply_window_icon(window):
    """Apply the modern custom .ico to a window if available."""
    icon_path = resource_path("app_icon.ico")
    if os.path.exists(icon_path):
        try:
            window.iconbitmap(icon_path)
        except Exception:
            pass


def format_number(value):
    """Format numbers cleanly without trailing .0 when integral."""
    try:
        num = float(value)
        if num.is_integer():
            return f"{int(num):,}".replace(",", " ")
        return f"{num:,.2f}".replace(",", " ")
    except (TypeError, ValueError):
        return str(value)


def process_readings(df1, df2, threshold=DEFAULT_DIFF_THRESHOLD, confirm_callback=None, progress_callback=None):
    """
    Process meter readings from df1 into df2.

    Returns a tuple: (updated_df2, stats_dict, cancelled_bool)
    """
    required_df1 = {"Номер ПУ", "Текущие показания"}
    required_df2 = {"Номер ПУ", "Предыдущие показания"}

    missing_df1 = required_df1 - set(df1.columns)
    if missing_df1:
        raise ValueError(f"В Файле 1 отсутствуют столбцы: {', '.join(sorted(missing_df1))}")

    missing_df2 = required_df2 - set(df2.columns)
    if missing_df2:
        raise ValueError(f"В Файле 2 отсутствуют столбцы: {', '.join(sorted(missing_df2))}")

    result_df = df2.copy()
    total_rows = len(result_df)

    stats = {
        "total": total_rows,
        "updated": 0,
        "approved": 0,
        "custom": 0,
        "skipped": 0,
        "fallback_prev": 0,
        "not_found": 0,
        "events": [],
    }

    bulk_decision = None  # None, "approve", or "skip"

    for i, (index, row) in enumerate(result_df.iterrows(), start=1):
        pu_number = row["Номер ПУ"]
        previous_reading = row["Предыдущие показания"]
        matches = df1.loc[df1["Номер ПУ"] == pu_number, "Текущие показания"].values

        if len(matches) > 0:
            current_reading_file1 = matches[0]

            if pd.isna(current_reading_file1):
                result_df.at[index, "Текущие показания"] = previous_reading
                stats["fallback_prev"] += 1
            elif pd.isna(previous_reading):
                result_df.at[index, "Текущие показания"] = current_reading_file1
                stats["updated"] += 1
            elif previous_reading >= current_reading_file1:
                result_df.at[index, "Текущие показания"] = previous_reading
                stats["fallback_prev"] += 1
            else:
                diff = current_reading_file1 - previous_reading
                if diff > threshold:
                    if bulk_decision is not None:
                        decision = bulk_decision
                    elif confirm_callback is not None:
                        decision = confirm_callback(pu_number, previous_reading, current_reading_file1, diff)
                    else:
                        decision = "approve"

                    if isinstance(decision, tuple) and decision[0] == "custom":
                        custom_val = decision[1]
                        if (
                            isinstance(custom_val, float)
                            and "Текущие показания" in result_df.columns
                            and pd.api.types.is_integer_dtype(result_df["Текущие показания"].dtype)
                        ):
                            result_df["Текущие показания"] = result_df["Текущие показания"].astype(float)
                        result_df.at[index, "Текущие показания"] = custom_val
                        stats["custom"] += 1
                        stats["events"].append(
                            f"[Своё значение] ПУ {pu_number}: {format_number(previous_reading)} -> "
                            f"{format_number(custom_val)} (вместо {format_number(current_reading_file1)})"
                        )
                    elif decision == "cancel":
                        return result_df, stats, True
                    elif decision == "approve_all":
                        bulk_decision = "approve"
                        decision = "approve"
                    elif decision == "skip_all":
                        bulk_decision = "skip"
                        decision = "skip"

                    if not (isinstance(decision, tuple) and decision[0] == "custom"):
                        if decision == "approve":
                            result_df.at[index, "Текущие показания"] = current_reading_file1
                            stats["approved"] += 1
                            stats["events"].append(
                                f"[Подтверждено] ПУ {pu_number}: {format_number(previous_reading)} -> "
                                f"{format_number(current_reading_file1)} (+{format_number(diff)})"
                            )
                        else:
                            stats["skipped"] += 1
                            stats["events"].append(
                                f"[Пропущено] ПУ {pu_number}: {format_number(previous_reading)} -> "
                                f"{format_number(current_reading_file1)} (+{format_number(diff)})"
                            )
                else:
                    result_df.at[index, "Текущие показания"] = current_reading_file1
                    stats["updated"] += 1
        else:
            stats["not_found"] += 1

        if progress_callback is not None:
            progress_callback(i, total_rows)

    return result_df, stats, False


class DifferenceConfirmDialog(ctk.CTkToplevel):
    """Modern modal notification dialog when reading difference exceeds threshold."""

    def __init__(self, parent, pu_number, prev_val, new_val, diff_val, threshold):
        super().__init__(parent)
        self.result = "skip"

        self.title("Проверка разницы показаний")
        self.geometry("520x465")
        self.resizable(False, False)
        apply_window_icon(self)

        # Play subtle Windows notification sound
        if winsound is not None:
            try:
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except Exception:
                pass

        self.transient(parent)
        self.protocol("WM_DELETE_WINDOW", self._on_skip)

        self._build_ui(pu_number, prev_val, new_val, diff_val, threshold)
        self._center_on_parent(parent)

        # Ensure CTkToplevel is mapped and visible before grabbing input (Windows DWM withdraw workaround)
        self.deiconify()
        self.lift()
        self.update_idletasks()
        self.wait_visibility()
        self.grab_set()
        self.focus_force()
        self.after(30, self._ensure_visible)
        self.wait_window()

    def _ensure_visible(self):
        if self.winfo_exists():
            self.deiconify()
            self.lift()
            self.focus_force()

    def _center_on_parent(self, parent):
        self.update_idletasks()
        pw = parent.winfo_width()
        ph = parent.winfo_height()
        px = parent.winfo_rootx()
        py = parent.winfo_rooty()
        w = self.winfo_width()
        h = self.winfo_height()
        x = px + (pw - w) // 2
        y = py + (ph - h) // 2
        self.geometry(f"+{max(x, 0)}+{max(y, 0)}")

    def _build_ui(self, pu_number, prev_val, new_val, diff_val, threshold):
        container = ctk.CTkFrame(self, fg_color="transparent")
        container.pack(fill="both", expand=True, padx=22, pady=20)

        # Header badge + title
        header_frame = ctk.CTkFrame(container, fg_color="transparent")
        header_frame.pack(fill="x", pady=(0, 12))

        badge = ctk.CTkLabel(
            header_frame,
            text="!",
            width=36,
            height=36,
            corner_radius=18,
            fg_color=("#F59E0B", "#D97706"),
            text_color="#FFFFFF",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
        )
        badge.pack(side="left", padx=(0, 12))

        title_box = ctk.CTkFrame(header_frame, fg_color="transparent")
        title_box.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_box,
            text=f"Разница больше {format_number(threshold)}",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            title_box,
            text="Подтвердить новые показания или пропустить этот счетчик?",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray40", "gray70"),
            anchor="w",
        ).pack(fill="x")

        # Details card
        card = ctk.CTkFrame(container, corner_radius=12, border_width=1, border_color=("gray80", "gray28"))
        card.pack(fill="x", pady=(0, 18))

        rows = [
            ("Номер ПУ", str(pu_number), None),
            ("Предыдущие показания", format_number(prev_val), None),
            ("Новые показания", format_number(new_val), None),
            ("Разница", f"+{format_number(diff_val)}", ("#D97706", "#FBBF24")),
        ]

        for idx, (label_text, value_text, highlight_color) in enumerate(rows):
            row_frame = ctk.CTkFrame(card, fg_color="transparent")
            row_frame.pack(fill="x", padx=16, pady=(10 if idx == 0 else 4, 10 if idx == len(rows) - 1 else 4))

            ctk.CTkLabel(
                row_frame,
                text=label_text,
                font=ctk.CTkFont(family="Segoe UI", size=13),
                text_color=("gray40", "gray70"),
                anchor="w",
            ).pack(side="left")

            val_kwargs = {
                "text": value_text,
                "font": ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
                "anchor": "e",
            }
            if highlight_color is not None:
                val_kwargs["text_color"] = highlight_color

            ctk.CTkLabel(row_frame, **val_kwargs).pack(side="right")

        # Custom number entry section
        custom_frame = ctk.CTkFrame(container, fg_color="transparent")
        custom_frame.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(
            custom_frame,
            text="Или введите свои показания:",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray35", "gray72"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        custom_row = ctk.CTkFrame(custom_frame, fg_color="transparent")
        custom_row.pack(fill="x")

        self.custom_var = tk.StringVar()
        self.custom_entry = ctk.CTkEntry(
            custom_row,
            textvariable=self.custom_var,
            placeholder_text="Введите число...",
            height=38,
            corner_radius=9,
            font=ctk.CTkFont(family="Segoe UI", size=13),
        )
        self.custom_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.custom_entry.bind("<Return>", lambda _e: self._on_custom())

        ctk.CTkButton(
            custom_row,
            text="Применить",
            width=120,
            height=38,
            corner_radius=9,
            fg_color=("#2563EB", "#1D4ED8"),
            hover_color=("#1D4ED8", "#1E40AF"),
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=self._on_custom,
        ).pack(side="right")

        self.custom_error_label = ctk.CTkLabel(
            custom_frame,
            text="",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=("#DC2626", "#F87171"),
            anchor="w",
            height=16,
        )
        self.custom_error_label.pack(fill="x", pady=(2, 0))

        # Primary action buttons
        primary_row = ctk.CTkFrame(container, fg_color="transparent")
        primary_row.pack(fill="x", pady=(0, 10))
        primary_row.columnconfigure((0, 1), weight=1)

        ctk.CTkButton(
            primary_row,
            text="Подтвердить",
            height=40,
            corner_radius=10,
            fg_color=("#10B981", "#059669"),
            hover_color=("#059669", "#047857"),
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._on_approve,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 6))

        ctk.CTkButton(
            primary_row,
            text="Пропустить",
            height=40,
            corner_radius=10,
            fg_color=("#E5E7EB", "#374151"),
            hover_color=("#D1D5DB", "#4B5563"),
            text_color=("#111827", "#F9FAFB"),
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            command=self._on_skip,
        ).grid(row=0, column=1, sticky="ew", padx=(6, 0))

        # Bulk / cancel secondary actions
        secondary_row = ctk.CTkFrame(container, fg_color="transparent")
        secondary_row.pack(fill="x")
        secondary_row.columnconfigure((0, 1, 2), weight=1)

        ctk.CTkButton(
            secondary_row,
            text="Подтвердить все",
            height=30,
            corner_radius=8,
            fg_color="transparent",
            border_width=1,
            border_color=("gray75", "gray35"),
            text_color=("gray25", "gray80"),
            hover_color=("gray90", "gray25"),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._on_approve_all,
        ).grid(row=0, column=0, sticky="ew", padx=(0, 4))

        ctk.CTkButton(
            secondary_row,
            text="Пропустить все",
            height=30,
            corner_radius=8,
            fg_color="transparent",
            border_width=1,
            border_color=("gray75", "gray35"),
            text_color=("gray25", "gray80"),
            hover_color=("gray90", "gray25"),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._on_skip_all,
        ).grid(row=0, column=1, sticky="ew", padx=4)

        ctk.CTkButton(
            secondary_row,
            text="Отмена",
            height=30,
            corner_radius=8,
            fg_color="transparent",
            border_width=1,
            border_color=("#FCA5A5", "#7F1D1D"),
            text_color=("#DC2626", "#F87171"),
            hover_color=("#FEE2E2", "#450A0A"),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._on_cancel,
        ).grid(row=0, column=2, sticky="ew", padx=(4, 0))

    def _on_custom(self):
        raw = self.custom_var.get().strip().replace(" ", "").replace(",", ".")
        if not raw:
            self.custom_error_label.configure(text="Введите число для применения.")
            self.custom_entry.focus_set()
            return
        try:
            num = float(raw)
            val = int(num) if num.is_integer() else num
        except ValueError:
            self.custom_error_label.configure(text="Некорректное число. Пример: 1250 или 1250.5")
            self.custom_entry.focus_set()
            return
        self.result = ("custom", val)
        self.destroy()

    def _on_approve(self):
        self.result = "approve"
        self.destroy()

    def _on_skip(self):
        self.result = "skip"
        self.destroy()

    def _on_approve_all(self):
        self.result = "approve_all"
        self.destroy()

    def _on_skip_all(self):
        self.result = "skip_all"
        self.destroy()

    def _on_cancel(self):
        self.result = "cancel"
        self.destroy()


class ElectricityCounterApp(ctk.CTk):
    """Modern desktop UI for Electricity Counter Excel Processor."""

    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("Dark")
        ctk.set_default_color_theme("blue")

        self.title("Обработка показаний")
        self.geometry("720x620")
        self.minsize(640, 560)
        apply_window_icon(self)

        self.file1_var = tk.StringVar()
        self.file2_var = tk.StringVar()
        self.threshold_var = tk.StringVar(value=str(int(DEFAULT_DIFF_THRESHOLD)))
        self.appearance_var = tk.StringVar(value="Темная")

        self._build_ui()

    def _build_ui(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.pack(fill="both", expand=True, padx=26, pady=22)

        # Header
        header = ctk.CTkFrame(main, fg_color="transparent")
        header.pack(fill="x", pady=(0, 18))

        title_area = ctk.CTkFrame(header, fg_color="transparent")
        title_area.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            title_area,
            text="⚡ Обработка показаний",
            font=ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            title_area,
            text="Сверка показаний счетчиков с контролем больших расхождений",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray40", "gray65"),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        theme_switch = ctk.CTkSegmentedButton(
            header,
            values=["Темная", "Светлая"],
            variable=self.appearance_var,
            command=self._toggle_theme,
            height=32,
            corner_radius=8,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        theme_switch.pack(side="right", anchor="ne", pady=4)

        # File Selection Card
        files_card = ctk.CTkFrame(main, corner_radius=14, border_width=1, border_color=("gray82", "gray24"))
        files_card.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(
            files_card,
            text="Файлы Excel",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            anchor="w",
        ).pack(fill="x", padx=18, pady=(14, 8))

        self._build_file_row(
            files_card,
            label="Файл 1 — Счетчики",
            placeholder="Выберите файл со счетчиками (.xlsx)...",
            var=self.file1_var,
        )

        self._build_file_row(
            files_card,
            label="Файл 2 — Интегральные показания",
            placeholder="Выберите файл с интегральными показаниями (.xlsx)...",
            var=self.file2_var,
            bottom_pad=16,
        )

        # Settings Card
        settings_card = ctk.CTkFrame(main, corner_radius=14, border_width=1, border_color=("gray82", "gray24"))
        settings_card.pack(fill="x", pady=(0, 16))

        settings_inner = ctk.CTkFrame(settings_card, fg_color="transparent")
        settings_inner.pack(fill="x", padx=18, pady=14)

        settings_text = ctk.CTkFrame(settings_inner, fg_color="transparent")
        settings_text.pack(side="left", fill="x", expand=True)

        ctk.CTkLabel(
            settings_text,
            text="Порог уведомления о разнице",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            anchor="w",
        ).pack(fill="x")

        ctk.CTkLabel(
            settings_text,
            text="Если разница между показаниями больше порога, появится запрос на подтверждение",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=("gray40", "gray65"),
            anchor="w",
        ).pack(fill="x", pady=(2, 0))

        self.threshold_entry = ctk.CTkEntry(
            settings_inner,
            textvariable=self.threshold_var,
            width=96,
            height=36,
            corner_radius=8,
            justify="center",
            font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
        )
        self.threshold_entry.pack(side="right", padx=(12, 0))

        # Action Button + Progress
        self.process_btn = ctk.CTkButton(
            main,
            text="Обработать файлы",
            height=46,
            corner_radius=12,
            font=ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            command=self._handle_process,
        )
        self.process_btn.pack(fill="x", pady=(0, 12))

        progress_frame = ctk.CTkFrame(main, fg_color="transparent")
        progress_frame.pack(fill="x", pady=(0, 10))

        self.status_label = ctk.CTkLabel(
            progress_frame,
            text="Готово к обработке",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray40", "gray65"),
            anchor="w",
        )
        self.status_label.pack(fill="x", pady=(0, 6))

        self.progress_bar = ctk.CTkProgressBar(progress_frame, height=8, corner_radius=4)
        self.progress_bar.pack(fill="x")
        self.progress_bar.set(0)

        # Activity Log Card
        log_card = ctk.CTkFrame(main, corner_radius=14, border_width=1, border_color=("gray82", "gray24"))
        log_card.pack(fill="both", expand=True)

        log_header = ctk.CTkFrame(log_card, fg_color="transparent")
        log_header.pack(fill="x", padx=16, pady=(10, 4))

        ctk.CTkLabel(
            log_header,
            text="Журнал обработки",
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            anchor="w",
        ).pack(side="left")

        ctk.CTkButton(
            log_header,
            text="Очистить",
            width=72,
            height=24,
            corner_radius=6,
            fg_color="transparent",
            hover_color=("gray88", "gray25"),
            text_color=("gray40", "gray65"),
            font=ctk.CTkFont(family="Segoe UI", size=11),
            command=self._clear_log,
        ).pack(side="right")

        self.log_box = ctk.CTkTextbox(
            log_card,
            corner_radius=10,
            font=ctk.CTkFont(family="Consolas", size=12),
            state="disabled",
            activate_scrollbars=True,
        )
        self.log_box.pack(fill="both", expand=True, padx=14, pady=(0, 12))

    def _build_file_row(self, parent, label, placeholder, var, bottom_pad=10):
        block = ctk.CTkFrame(parent, fg_color="transparent")
        block.pack(fill="x", padx=18, pady=(0, bottom_pad))

        ctk.CTkLabel(
            block,
            text=label,
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=("gray35", "gray72"),
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        row = ctk.CTkFrame(block, fg_color="transparent")
        row.pack(fill="x")

        entry = ctk.CTkEntry(
            row,
            textvariable=var,
            placeholder_text=placeholder,
            height=38,
            corner_radius=9,
            font=ctk.CTkFont(family="Segoe UI", size=12),
        )
        entry.pack(side="left", fill="x", expand=True, padx=(0, 10))

        btn = ctk.CTkButton(
            row,
            text="Выбрать",
            width=104,
            height=38,
            corner_radius=9,
            fg_color=("#E5E7EB", "#2B3445"),
            hover_color=("#D1D5DB", "#374151"),
            text_color=("#111827", "#F9FAFB"),
            font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold"),
            command=lambda: self._load_file(var),
        )
        btn.pack(side="right")

    def _toggle_theme(self, choice):
        ctk.set_appearance_mode("Dark" if choice == "Темная" else "Light")

    def _load_file(self, target_var):
        file_path = filedialog.askopenfilename(
            title="Выберите файл Excel",
            filetypes=[("Excel files", "*.xlsx *.xls"), ("All files", "*.*")],
        )
        if file_path:
            target_var.set(file_path)
            self._append_log(f"Выбран файл: {os.path.basename(file_path)}")

    def _append_log(self, message):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", message + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def _parse_threshold(self):
        raw = self.threshold_var.get().strip().replace(",", ".")
        try:
            value = float(raw)
            if value < 0:
                raise ValueError
            return value
        except ValueError:
            messagebox.showerror("Ошибка", "Порог разницы должен быть неотрицательным числом (например, 350).")
            return None

    def _handle_process(self):
        file1_path = self.file1_var.get().strip()
        file2_path = self.file2_var.get().strip()

        if not file1_path or not file2_path:
            messagebox.showerror("Ошибка", "Пожалуйста, выберите оба файла.")
            return

        threshold = self._parse_threshold()
        if threshold is None:
            return

        self.process_btn.configure(state="disabled", text="Обработка...")
        self.progress_bar.set(0)
        self.status_label.configure(text="Чтение файлов Excel...")
        self.update_idletasks()

        try:
            df1 = pd.read_excel(file1_path)
            df2 = pd.read_excel(file2_path)

            self._append_log(f"--- Начало обработки (порог разницы > {format_number(threshold)}) ---")

            def on_confirm(pu_number, prev_val, new_val, diff_val):
                dialog = DifferenceConfirmDialog(
                    self,
                    pu_number=pu_number,
                    prev_val=prev_val,
                    new_val=new_val,
                    diff_val=diff_val,
                    threshold=threshold,
                )
                return dialog.result

            def on_progress(done, total):
                if total > 0:
                    self.progress_bar.set(done / total)
                    self.status_label.configure(text=f"Обработано {done} из {total}...")
                    self.update_idletasks()

            result_df, stats, cancelled = process_readings(
                df1,
                df2,
                threshold=threshold,
                confirm_callback=on_confirm,
                progress_callback=on_progress,
            )

            for event in stats["events"]:
                self._append_log(event)

            if cancelled:
                self.status_label.configure(text="Обработка отменена пользователем.")
                self._append_log("Обработка отменена пользователем.")
                return

            output_path = filedialog.asksaveasfilename(
                title="Сохранить результат",
                defaultextension=".xlsx",
                filetypes=[("Excel files", "*.xlsx")],
            )

            if output_path:
                result_df.to_excel(output_path, index=False)
                summary = (
                    f"Готово! Обновлено: {stats['updated']} | "
                    f"Подтверждено: {stats['approved']} | "
                    f"Вручную: {stats['custom']} | "
                    f"Пропущено: {stats['skipped']}"
                )
                self.status_label.configure(text=summary)
                self._append_log(f"Сохранено: {output_path}")
                self._append_log(summary)
                messagebox.showinfo(
                    "Успешно",
                    f"Файл успешно обработан и сохранен.\n\n"
                    f"Всего строк: {stats['total']}\n"
                    f"Обновлено автоматически: {stats['updated']}\n"
                    f"Подтверждено (> {format_number(threshold)}): {stats['approved']}\n"
                    f"Введено вручную: {stats['custom']}\n"
                    f"Пропущено (> {format_number(threshold)}): {stats['skipped']}\n"
                    f"Оставлено предыдущее значение: {stats['fallback_prev']}",
                )
            else:
                self.status_label.configure(text="Сохранение отменено.")
                self._append_log("Сохранение отменено пользователем.")
        except Exception as e:
            self.status_label.configure(text="Ошибка при обработке.")
            self._append_log(f"Ошибка: {e}")
            messagebox.showerror("Ошибка", str(e))
        finally:
            self.process_btn.configure(state="normal", text="Обработать файлы")


if __name__ == "__main__":
    app = ElectricityCounterApp()
    app.mainloop()
