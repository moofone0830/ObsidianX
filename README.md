# AV Scanner（輕量級 Python 防毒掃描器）

結合 **YARA 特徵碼掃描** 與 **SHA-256 雜湊比對** 的防毒掃描工具，同時提供 **輕量 CLI**（適合排程與自動化腳本）與 **CustomTkinter 桌面 GUI**。

## 核心功能
- **YARA 特徵碼引擎**：自動載入 `rules/*.yar`（內建 EICAR 標準測試特徵與常見可疑腳本行為規則）。
- **SHA-256 雜湊比對**：比對 `rules/hashes.json` 黑名單，並支援雜湊／路徑白名單。
- **安全隔離區（Quarantine）**：將威脅檔案以 `.quar` 封裝隔離並記錄原路徑，支援隨時還原或永久刪除。
- **雙介面支援**：CLI（含 `--json` 與標準 Exit Code `0/1/2`）與現代化深色桌面 GUI。

## 使用方式

### 1. 啟動桌面 GUI
```powershell
.venv\Scripts\python.exe -m av_scanner.gui
```

### 2. 使用 CLI 掃描
```powershell
# 掃描指定資料夾
.venv\Scripts\python.exe -m av_scanner.cli scan C:\path\to\folder

# 掃描並輸出 JSON 報告，同時自動隔離威脅
.venv\Scripts\python.exe -m av_scanner.cli scan C:\path\to\folder --json --quarantine

# 查看規則庫資訊
.venv\Scripts\python.exe -m av_scanner.cli info

# 管理隔離區
.venv\Scripts\python.exe -m av_scanner.cli quarantine list
.venv\Scripts\python.exe -m av_scanner.cli quarantine restore <item_id>
.venv\Scripts\python.exe -m av_scanner.cli quarantine delete <item_id>
```

### 3. 執行自動化測試
```powershell
.venv\Scripts\python.exe -m pytest -v
```
