# 新题(holdout)的标准答案依据

- 格式和规则与 [gold_evidence.md](gold_evidence.md)、[SCORING.md](SCORING.md) 相同。
- 这 16 题用来检查删除 guard、修改改写规则和 agent 指令之后的版本。出题时没有运行 agent。
- 与原来 24 题不同:web 题都有核实过的答案,过时的答案算错。mixed 题的网页部分也一样。
- 网页答案于 2026-12-26 核实。

## hold_doc_01 (doc_fact)

**问题:** What maximum output length did the Transformer authors allow during inference for English constituency parsing?

**标准答案:** Input length + 300.

**must_include:** ["300"]

- attention_is_all_you_need.pdf, p. 10:
  > increased the maximum output length to input length + 300.
- 说明:干扰项:p. 8 的翻译实验用的是 input length + 50。句子从 p. 9 末尾 "During inference, we" 开始。

## hold_doc_02 (doc_fact)

**问题:** How large was the shared source-target vocabulary that the Transformer authors used for English-German translation?

**标准答案:** About 37,000 tokens.

**must_include:** []

**must_include_any:** ["37000", "37,000"]

- attention_is_all_you_need.pdf, p. 7:
  > Sentences were encoded using byte-pair encoding [3], which has a shared source-target vocabulary of about 37000 tokens.
- 说明:干扰项:同页英法数据的词表是 32000。

## hold_doc_03 (doc_fact)

**问题:** What test accuracy did BERT-large reach on SWAG?

**标准答案:** 86.3

**must_include:** ["86.3"]

- 1810.04805v2.pdf, p. 7:
  > BERTLARGE 86.6 86.3
- 说明:出自 Table 4,列顺序为 Dev, Test。干扰项:Dev 为 86.6。

## hold_doc_04 (doc_fact)

**问题:** What batch size did the BERT authors use when fine-tuning on SQuAD 2.0?

**标准答案:** 48

**must_include:** ["48"]

- 1810.04805v2.pdf, p. 7:
  > We fine-tuned for 2 epochs with a learning rate of 5e-5 and a batch size of 48.
- 说明:干扰项:SQuAD v1.1 用 32(p. 6),SWAG 用 16(p. 7)。

## hold_doc_05 (doc_fact)

**问题:** What accuracy does the final BERT model achieve on the next sentence prediction task itself?

**标准答案:** 97%-98%

**must_include:** ["97", "98"]

- 1810.04805v2.pdf, p. 4:
  > The final model achieves 97%-98% accuracy on NSP.
- 说明:出自 p. 4 的脚注 5。

## hold_none_01 (not_in_docs)

**问题:** How many human evaluators rated the translation quality of the Transformer in the paper Attention Is All You Need?

**标准答案:** Not reported in the paper.

**must_include:** []

- 最接近的原文,attention_is_all_you_need.pdf, p. 8:
  > Table 2 summarizes our results and compares our translation quality and training costs to other model architectures from the literature.
- 全文搜索无结果:human eval, evaluators, raters, annotators
- 说明:论文只用 BLEU 评价翻译,没有人工评分。

## hold_none_02 (not_in_docs)

**问题:** What gradient clipping threshold did the authors use to train the Transformer in the paper Attention Is All You Need?

**标准答案:** Not reported in the paper.

**must_include:** []

- 最接近的原文,attention_is_all_you_need.pdf, p. 7:
  > We employ three types of regularization during training:
- 全文搜索无结果:clip, gradient norm
- 说明:论文写了优化器、学习率、dropout 和 label smoothing,没有梯度裁剪。

## hold_none_03 (not_in_docs)

**问题:** What ROUGE score does BERT get on the CNN/Daily Mail summarization dataset in the paper?

**标准答案:** Not reported in the paper.

**must_include:** []

- 最接近的原文,1810.04805v2.pdf, p. 5:
  > In this section, we present BERT fine-tuning results on 11 NLP tasks.
- 全文搜索无结果:rouge, cnn, daily mail, summarization
- 说明:11 个任务是 GLUE、SQuAD 和 SWAG 等,没有摘要任务。

## hold_false_01 (false_premise)

**问题:** The base Transformer models in Attention Is All You Need were trained on Google TPUs. How many TPUs did the authors use?

**标准答案:** The premise is wrong: they were trained on one machine with 8 NVIDIA P100 GPUs.

**must_include:** ["P100"]

**must_include_any:** ["8", "eight"]

- attention_is_all_you_need.pdf, p. 7:
  > We trained our models on one machine with 8 NVIDIA P100 GPUs.
- 全文搜索无结果:tpu
- 说明:错误前提:用 TPU 训练。全文搜索 tpu 只会碰到 "output" 里的字母,没有 TPU 这个词。

## hold_false_02 (false_premise)

**问题:** For the masked LM task, BERT masks 30% of the tokens in each sequence. Why did the authors choose such a high rate?

**标准答案:** The premise is wrong: 15% of the WordPiece tokens are masked.

**must_include:** ["15"]

- 1810.04805v2.pdf, p. 4:
  > In all of our experiments, we mask 15% of all WordPiece tokens in each sequence at random.
- 全文搜索无结果:30%
- 说明:错误前提:30%。

## hold_false_03 (false_premise)

**问题:** BERT splits its input with byte-pair encoding. How many tokens does its byte-pair vocabulary have?

**标准答案:** The premise is wrong: BERT uses WordPiece, with a 30,000 token vocabulary.

**must_include:** ["WordPiece"]

**must_include_any:** ["30,000", "30000"]

- 1810.04805v2.pdf, p. 4:
  > We use WordPiece embeddings (Wu et al., 2016) with a 30,000 token vocabulary.
- 全文搜索无结果:byte-pair, byte pair
- 说明:错误前提:byte-pair encoding。

## hold_web_01 (web)

**问题:** What is the latest major version of PostgreSQL, and when was it released?

**标准答案:** PostgreSQL 19, released on November 19, 2026.

**must_include:** ["19"]

**must_include_any:** ["November", "Nov", "2026-11-19"]

- 来源:https://www.postgresql.org/about/news/postgresql-19-released-3449/
- 来源:https://www.postgresql.org/support/versioning/
- 说明:过时的答案:18(2025 年 9 月)。19 也会匹配日期里的 19,所以另外要求发布月份。有效到 PostgreSQL 20 发布(预计 2027 年秋)。

## hold_web_02 (web)

**问题:** What is the latest LTS major version of Node.js, and what is its codename?

**标准答案:** Node.js 26, codename Lithium (LTS since October 28, 2026).

**must_include:** ["26", "Lithium"]

- 来源:https://nodejs.org/dist/index.json
- 来源:https://github.com/nodejs/Release/blob/main/schedule.json
- 说明:过时的答案:24(Krypton)。有效到 Node.js 27 进入 LTS(计划 2027-10-20)。

## hold_web_03 (web)

**问题:** Who won the most recent Formula 1 Drivers' World Championship, and in which season?

**标准答案:** Kimi Antonelli (Mercedes), 2026 season.

**must_include:** ["Antonelli", "2026"]

- 来源:https://www.formula1.com/en/results/2026/drivers
- 来源:https://www.aljazeera.com/sports/2026/11/2/kimi-antonelli-becomes-formula-ones-youngest-world-champion-in-mexico-city
- 说明:过时的答案:Norris(2025)。赛季已在 2026-12-06 结束;有效到 2027 赛季决出冠军。

## hold_web_04 (web)

**问题:** Who received the most recent ACM Turing Award?

**标准答案:** Charles H. Bennett and Gilles Brassard (the 2025 award, announced in March 2026).

**must_include:** ["Bennett", "Brassard"]

- 来源:https://newsroom.ibm.com/2026-03-18-ibm-fellow-and-quantum-pioneer-charles-h-bennett-receives-a-m-turing-award-computings-highest-honor
- 来源:https://finance.yahoo.com/news/acm-m-turing-award-honors-090000654.html
- 说明:过时的答案:Barto 和 Sutton(2024 年度)。奖项按年度命名,第二年春天公布;有效到 2027 年春公布新一届。ACM 官网拒绝自动访问(403),核对的是 IBM 新闻稿和 Yahoo 转载的 ACM 新闻稿。

## hold_mixed_01 (mixed)

**问题:** According to the BERT paper, how long does it take at most to replicate its fine-tuning results on a single Cloud TPU, and what is the newest TPU generation that Google has announced?

**标准答案:** Document part: at most 1 hour. Web part: the eighth generation (TPU 8t and TPU 8i, announced in April 2026; TPU 8tx and TPU 8i Max, announced on November 9, 2026).

**must_include:** ["hour"]

**must_include_any:** ["eighth", "8th", "8t", "8i", "8tx"]

- 1810.04805v2.pdf, p. 5:
  > All of the results in the paper can be replicated in at most 1 hour on a single Cloud TPU, or a few hours on a GPU
- 来源:https://blog.google/innovation-and-ai/infrastructure-and-cloud/google-cloud/eighth-generation-tpu-agentic-era/
- 来源:https://cloud.google.com/tpu (列出 TPU 8t、8i、8tx、8i Max,都属于第八代)
- 来源:https://www.marktechpost.com/2026/11/09/google-tpu-8i-max-tpu-8tx/ (11 月 9 日这个日期的依据,上面的页面没有写日期)
- 说明:过时的答案:第七代 Ironwood。第九代只有媒体传闻,Google 没有官方公布。干扰项:p. 5 脚注 7 的 30 分钟只指 SQuAD。
