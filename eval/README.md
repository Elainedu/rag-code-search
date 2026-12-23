# RAG 評測

用固定題庫量測這套 RAG 系統「找得準不準」和「答得對不對」，
調整切塊大小、檢索片段數或更換模型時，可以用同一份題庫比較前後差異。

## 評測內容

| 項目 | 說明 |
|---|---|
| 知識庫 | 本工具自己的程式碼與文件（`rag_*.py`、`config.yaml`、`*.md`）＋ `corpus/customer-service/`（Spring Boot 客服系統範例專案，Java） |
| 題庫 | `questions.yaml`，30 題：查 Java 專案 16 題、查本工具 10 題、知識庫裡沒有答案的題目 4 題 |
| 檢索指標 | Hit@1、Hit@3、Hit@k、MRR@k：正確檔案的片段是否出現在檢索結果前幾名 |
| 回答指標 | 回答正確率（包含指定關鍵字）、引用正確檔案比例、無答案題的拒答率（測試 LLM 會不會編造） |

知識庫和題庫都放在 repo 裡，clone 下來就能重現，不需要另外準備專案。
`corpus/customer-service/` 取自 [customer-service-springboot](https://github.com/Elainedu/customer-service-springboot)（commit `2478a2e`，不含 `chat.db`）。
切塊方式、提示詞與實際查詢（`rag_builder.py`、`rag_query.py`）共用同一份程式碼。

## 使用方式

```bash
# 1. 只檢查題庫（不需要任何模型）：確認每題的關鍵字都出現在標準答案檔案中
python eval/run_eval.py --check

# 2. 只評檢索（需要 Ollama + Embedding 模型）
python eval/run_eval.py --retrieval-only

# 3. 檢索 + 回答（另外需要 config.yaml 裡的 LLM API）
python eval/run_eval.py

# 比較不同切塊大小（格式：大小:重疊，逗號分隔）
python eval/run_eval.py --retrieval-only --chunks 800:160,1500:300,2500:500

# 其他選項
python eval/run_eval.py --top-k 3          # 改變檢索片段數
python eval/run_eval.py --ids J01,T03      # 只跑指定題目
python eval/run_eval.py --rebuild          # 忽略快取，重建評測用知識庫
```

結果輸出到 `eval/results/`：
- `report.md`：總覽表、各類別結果與逐題結果（每題的正確檔案排名、前 3 名來源）
- `details.json`：每題的檢索結果與 LLM 完整回答，方便人工檢查

評測用的向量資料庫存在 `eval/.chroma/`，依「檔案內容＋Embedding 模型＋切塊設定」快取，
內容沒變就不會重新向量化。

## 新增題目

在 `questions.yaml` 加一筆：

```yaml
- id: J17
  category: java          # java / tool / unanswerable
  question: 你的問題？
  sources: [cs:src/main/resources/application.properties]   # 答案所在檔案；cs: = eval/corpus/customer-service/
  keywords: [["8081"], ["llama.cpp", "LLM"]]                 # 外層每組都要命中，內層任一同義詞即可
```

加完先執行 `python eval/run_eval.py --check`，確認關鍵字真的出現在 `sources` 檔案中。

## 限制

- 回答評分是規則式的關鍵字比對：答案用同義詞改寫可能被判錯，拒答判斷也可能漏判「先說找不到、再自行推測」的回答。
  `report.md` 的逐題結果與 `details.json` 的完整回答可供人工複核。
- 知識庫規模小（約 20 個檔案），適合比較設定之間的相對差異；
  實際專案的檔案更多、干擾更多，絕對數字通常會比較低。
