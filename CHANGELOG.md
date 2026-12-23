# 更新日誌

## 版本 2.1 (2026-12-23)

### 📊 新增評測
- **新增** `eval/`：30 題測試題庫（`questions.yaml`）與評測腳本（`run_eval.py`）
- 量測 Hit@1 / Hit@3 / Hit@k、MRR@k、回答正確率、引用正確檔案比例、無答案題拒答率
- 支援 `--chunks` 一次比較多組切塊設定，`--check` 不需模型即可驗證題庫
- 內附 Java 範例專案（`eval/corpus/customer-service/`）作為可重現的知識庫

### 🐛 修正
- `requirements.txt`：移除不存在的版本（`langchain-classic==0.3.6`、`chromadb==0.5.25`），改為 langchain 0.3 系列的相容版本範圍；移除需要 Python 3.11 的 `numpy==2.4.2` 鎖定
- `requirements.txt` 註解改為英文，修正繁體中文 Windows（cp950）上 `pip install -r` 讀檔失敗
- `rag_query.py`、`rag_web_ui.py`：未安裝 `langchain-classic` 時改從 `langchain.chains` 匯入 `RetrievalQA`（原本會設為 None 導致啟動失敗）
- `rag_query.py`：提示詞抽成 `PROMPT_TEMPLATE` 常數，供評測共用
- README：補充 Anaconda 環境閃退的排除方式，修正已移除的 `3_build_db.bat` 說明

## 版本 2.0 (2026-02-10)

### 🎉 重大更新

#### 1. 靈活的資料夾選擇
- **新增** 互動式資料夾選擇功能
- 建立知識庫時可選擇特定資料夾或全部資料夾
- 支援多個資料夾組合索引

#### 2. 多知識庫支援
- **新增** 可以為不同資料夾組合建立多個獨立知識庫
- 每個知識庫使用獨特的命名（如 `chroma_db_Module1_Module2`）
- 查詢時可選擇要使用的知識庫

#### 3. 全新的建置工具
- **重寫** `rag_builder.py` - 提供更好的使用者體驗
- **重寫** `rag_query.py` - 支援多知識庫選擇
- **重寫** `rag_web_ui.py` - 增強的 Web 介面

#### 4. 通用化設計
- **移除** 專案特定的硬編碼設定
- **新增** 支援多種程式語言和檔案類型
- **改進** 更靈活的配置選項

### 📝 新增檔案

- `rag_builder.py` - 互動式知識庫建置工具
- `rag_query.py` - 命令列查詢工具（支援多知識庫）
- `rag_web_ui.py` - Web UI 工具（支援多知識庫）
- `setup.bat/sh` - 環境安裝腳本
- `build.bat/sh` - 建置知識庫快捷腳本
- `query.bat/sh` - 查詢快捷腳本
- `web_ui.bat/sh` - Web UI 快捷腳本
- `.gitignore` - Git 忽略設定
- `LICENSE` - MIT 授權
- `QUICKSTART.md` - 快速開始指南
- `EXAMPLES.md` - 使用範例
- `CHANGELOG.md` - 本檔案

### 🔧 改進項目

#### config.yaml
- **移除** `include_dirs` 欄位（改為執行時選擇）
- **新增** 更多檔案類型支援（.ts, .tsx, .go, .rs 等）
- **新增** 更多排除目錄（.git, node_modules 等）
- **改進** 更清楚的註解和說明

#### requirements.txt
- **更新** 所有套件到最新穩定版本
- **指定** 明確的版本號碼，避免相容性問題
- **移除** 不必要的套件

#### README.md
- **重寫** 完整的說明文件
- **移除** 專案特定的內容
- **新增** 通用的使用說明
- **改進** 更清楚的安裝步驟

### 🚀 效能改進

- **優化** 向量資料庫命名策略
- **改進** 記憶體使用效率
- **新增** 索引資訊儲存（index_info.yaml）

### 🐛 錯誤修復

- 修復了多次建立知識庫時的覆蓋問題
- 改進了錯誤訊息的清晰度
- 修復了路徑相容性問題（Windows/Linux/Mac）

### 🎨 使用者體驗改進

- **新增** 彩色終端輸出
- **新增** 進度條顯示
- **改進** 錯誤處理和提示訊息
- **新增** 資料夾檔案數量預覽

### 📚 文件改進

- **新增** 快速開始指南（QUICKSTART.md）
- **新增** 使用範例文件（EXAMPLES.md）
- **新增** 更新日誌（本檔案）
- **改進** README.md 的結構和內容

---

## 版本 1.0 (2026-02-06)

### 初始版本

- 基本的 RAG 查詢功能
- 支援 Java、JSP、XML 等檔案類型
- Web UI 和命令列介面
- 固定的資料夾索引設定

---

## 從 v1.0 升級到 v2.0

如果你使用的是舊版本（v1.0），以下是升級步驟：

### 1. 備份舊的知識庫（可選）

```bash
# 如果你想保留舊的知識庫
cp -r chroma_db chroma_db_backup
```

### 2. 更新程式碼

```bash
git pull
```

### 3. 更新依賴套件

```bash
# 啟動虛擬環境
source venv/bin/activate  # Linux/Mac
venv\Scripts\activate     # Windows

# 更新套件
pip install -r requirements.txt
```

### 4. 更新設定檔

編輯 `config.yaml`，移除 `include_dirs` 欄位（現在改為執行時選擇）

### 5. 重新建立知識庫

```bash
# 使用新的建置工具
python rag_builder.py
```

### 6. 開始使用

```bash
# Web UI
python rag_web_ui.py

# 或命令列
python rag_query.py
```

---

## 未來規劃

### v2.1 (規劃中)
- [ ] 支援程式碼片段高亮顯示
- [ ] 新增歷史查詢記錄
- [ ] 支援匯出查詢結果

### v2.2 (規劃中)
- [ ] 支援增量索引（只索引新增/修改的檔案）
- [ ] 新增知識庫管理介面
- [ ] 支援自訂 Prompt 模板

### v3.0 (未來)
- [ ] 支援圖像和圖表的索引
- [ ] 支援多語言文件翻譯
- [ ] AI 輔助程式碼重構建議
