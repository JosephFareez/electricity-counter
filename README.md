# ⚡ Electricity Counter (Обработка показаний)

A modern Windows desktop application for reconciling and updating electricity meter readings between two Excel spreadsheets, with built-in anomaly detection for large reading jumps.

## Features

- **Modern UI** built with `customtkinter`, including **Dark / Light** theme switching (`Темная` / `Светлая`), a live progress bar, and an activity log (`Журнал обработки`).
- **Automated Reading Reconciliation** between:
  - **File 1 (`Счетчики`)** — source meter readings (`Номер ПУ`, `Текущие показания`)
  - **File 2 (`Интегральные показания`)** — target sheet (`Номер ПУ`, `Предыдущие показания`, `Текущие показания`)
- **Large Difference Confirmation (> 350 by default)**:
  - Configurable difference threshold (defaults to `350`).
  - When `Текущие показания - Предыдущие показания > threshold`, plays a notification sound and opens a modal confirmation dialog displaying the meter number, previous reading, new reading, and difference.
  - Supports **Approve (`Подтвердить`)**, **Skip (`Пропустить`)**, **Enter Custom Number (`Или введите свои показания` → `Применить`)**, **Approve All (`Подтвердить все`)**, **Skip All (`Пропустить все`)**, and **Cancel (`Отмена`)**.
- **Safe Fallback Logic**:
  - Missing or `NaN` reading in File 1 → keeps `Предыдущие показания`.
  - New reading `<= Предыдущие показания` → keeps `Предыдущие показания`.
  - Meter not found in File 1 → leaves row unchanged.
- **Standalone Windows Executable** packaged via PyInstaller with a custom multi-resolution icon (`app_icon.ico`).

## Expected Excel Columns

| File | Required Columns |
| --- | --- |
| **File 1 (Счетчики)** | `Номер ПУ`, `Текущие показания` |
| **File 2 (Интегральные показания)** | `Номер ПУ`, `Предыдущие показания` |

## Run from Source

```bash
# 1. Create and activate a virtual environment
python -m venv venv
venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Run the app
python excel_processor.py
```

## Build Standalone `.exe` (Windows)

```bash
pip install pyinstaller
pyinstaller --noconfirm excel_processor.spec
```

The compiled executable will be created at `dist/Обработка показание.exe`.

## Project Structure

- `excel_processor.py` — Main application (UI, confirmation dialog, and reading reconciliation logic)
- `app_icon.ico` — Multi-resolution application icon
- `excel_processor.spec` — PyInstaller build configuration
- `requirements.txt` — Python dependencies

## License

This project is licensed under the [MIT License](LICENSE).
