# AI / LLM demo 旁白稿

時間碼對應 [Qwen 與 gVisor demo 配音成片](2026-12-24-qwen-demo-final.mp4)，以六段錄音的實際長度調整。

## 00:00–00:28｜研究問題與任務

AI Agent 在執行任務的時候會呼叫 Python tool，而我們是用 gVisor 來隔離 tool 的執行環境。

我這邊做一個實驗，測試如果閒置的 container 被回收，做到一半的任務還能不能繼續？

這邊我讓 host 上的 Qwen 選擇 tool，先整理一份銷售資料，找出營收最高的地區。在兩次 tool call 中間，我會把原本的 container 回收掉。

*約 00:16 切到 terminal，接「這邊我讓 host 上的 Qwen」。*

## 00:28–00:46｜產生摘要

首先，本機的 Qwen 選擇 summary tool。控制程式會把這個 tool 交給 container A 執行，裡面的 Python 會讀取 CSV，算出各地區的營收，再把摘要存成 JSON 檔，保留在 host 上的 session 目錄。

## 00:46–01:00｜回收容器

第一步執行完之後，我們把 container A 回收掉。可以看到，現在 Docker 已經查不到原本的 container，但是這個 session 的 JSON 檔案還在，所以可以提供給下一個 container 使用。

## 01:00–01:14｜接續任務

接下來，Qwen 知道 summary 已經產生了，所以這次選擇 ranking tool。新的 container B 會讀取剛剛存下來的 summary，接著完成排名，算出營收最高的是第二地區。

## 01:14–01:31｜驗證

最後我們驗證三個部分。第一，前後的 container ID 不一樣；第二，JSON file 的 hash 一致；第三，ranking 的結果符合預期。這三項都通過，代表新的 container 成功接續了原本的任務。

## 01:31–01:48｜正式對照

正式實驗中，每組都跑了十二次。保留原本的 container，成功率是百分之百；重建 container 但沒有 summary，成功率是零；而重建後把同一個 session 的summary掛回去，成功率一樣是百分之百。
