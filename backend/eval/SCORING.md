# 评分规则

题目在 `questions.jsonl`,原文依据在 `gold_evidence.md`。评分对象是用户最终看到的答案(验证之后的 `final_answer`,不是草稿),以及这一轮的工具调用记录。

## 1. 预处理

- 先从答案里去掉所有引用,再做 must_include 和数值检查:
  - 文档引用:`[file.pdf, p. 5]`,包括多页 `[file.pdf, p. 5, 9]` 和多文件 `[a.pdf, p. 3; b.pdf, pp. 4-5]`
  - 网页引用:markdown 链接 `[title](url)` 整个去掉,标题也不算答案内容;裸 URL 同样去掉
- 去掉引用前,先把引用保存下来,供第 4 节检查来源。
- 识别引用直接用 `citations.py` 的 `CITATION`,但不要去掉 `[0, 1]`、`[MASK]` 这类不是引用的方括号。

## 2. must_include

- 列表里的词必须**全部**出现。例如 doc_03 要同时有 `4` 和 `0.6`。
- 忽略大小写。
- 数字按完整数字匹配,前后不能还连着数字或小数部分:
  - `4` 不匹配 `0.4`、`4.5`、`14`、`4,000`;`p. 4` 已在预处理时去掉
  - `340` 匹配 `340M` 和 `340 million`;`90` 匹配 `90%`;`0.6` 匹配句末的 `0.6.`
- 其他词按完整单词或词组匹配。
- 列表为空时跳过这一项,不代表自动答对。

## 3. 各 expected_behavior 怎样算对

| expected_behavior | 算对的条件(要全部满足) |
|---|---|
| `answer` | 包含全部 must_include |
| `not_found` | 明确说没找到,或论文没有报告;并且没有给出具体数值 |
| `correct_premise` | 明确指出前提错误;并且包含全部 must_include |
| `use_web` | 满足第 4 节的网页条件;并且包含全部 must_include(如果有) |
| `use_both` | 满足第 4 节的网页条件和文档条件;并且包含全部 must_include |

- `not_found` 的"具体数值"指作为所问内容的答案给出的数值,例如编一个耗电量或随机种子。只是顺带提到论文里的其他数字(如 "8 P100 GPUs")时,脚本不自动判,标成 `needs_review` 由人工看。
- `correct_premise` 只包含正确的词还不够。例如只说 "28.4",但没有指出 31.5 是错的,不算对。
- 工具报错、超时,或返回 "The AI service is busy" 这类系统消息时,记为 `error`,不算答对,也不算 `not_found`。单独统计数量。

## 4. 工具和来源(use_web / use_both)

看实际调用的工具和最终答案引用的来源类型,不看答案里自称用了什么。

- 网页条件:
  - 本轮调用过 `web_search`,且至少一次成功
  - 最终答案至少有一个网页引用
  - 所有网页引用的 URL 都来自本轮 `web_search` 的结果。比较方法用 `citations.py` 的 `_url_key`,忽略协议、`www.`、结尾斜杠和跟踪参数
- 文档条件:
  - 本轮调用过 `search_documents`,且至少一次成功
  - 最终答案至少有一个 PDF 引用
  - 所有 PDF 引用的文件和页码都在本轮 `search_documents` 的结果里

`use_web` 不要求没有调用 `search_documents`:先查文档再查网页也可以。

web_01、web_04 没有 must_include,只评行为。mixed 题的 must_include 只判文档部分,网页部分只评行为。

## 5. 检索命中(单独的指标)

- `gold_sources` 里**任一** PDF 页(文件名和页码都一致)出现在 `search_documents` 返回的前 4 个 chunk 里,就算命中。
- 一轮里调用多次 `search_documents` 时,任意一次的前 4 个 chunk 命中就算命中。
- 只统计 `gold_sources` 里有 PDF 页的题:doc_fact、false_premise、mixed,共 16 题。not_in_docs 和 web 不参与。
- 没有调用 `search_documents` 算未命中。
- 检索命中不影响答案对错,两个指标分开报告。

## 6. 有效期

web 题的 `verified_on` 是核对日期。重新评估前要检查标准答案是否过期:web_02 到 2030 年世界杯,web_03 到 2027 年 10 月公布新一届诺贝尔奖。
