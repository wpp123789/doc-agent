# 标准答案的原文依据

- 原文用 PyPDFLoader 读出。页码是 PDF 页码(从 1 开始),与入库的 `page` 一致。
- 引文只整理了换行、断词连字符和连字(如 ﬁ → fi),其余照原文。
- `attention_is_all_you_need.pdf` = Attention Is All You Need;`1810.04805v2.pdf` = BERT。
- `gold_sources` 有多个 PDF 页码时,每一页都能单独支持答案,引用其中任意一页即可。mixed 题还需要网页来源。
- not_in_docs 题的 `gold_sources` 为空,下面贴的是最接近、但不能回答问题的原文。

## doc_01 (doc_fact)

**问题:** What key dimension d_k does each attention head use in the base Transformer model?

**标准答案:** 64 (d_k = d_v = d_model / h = 512 / 8).

**must_include:** ["64"]

- attention_is_all_you_need.pdf, p. 5:
  > For each of these we use dk = dv = dmodel/h = 64.
- attention_is_all_you_need.pdf, p. 9:
  > base 6 512 2048 8 64 64 0.1 0.1 100K 4.92 25.8 65
- 说明:p. 9 是 Table 3 的 base 行,列顺序为 N, dmodel, dff, h, dk, dv, ...

## doc_02 (doc_fact)

**问题:** How long did each training step take for the base Transformer models?

**标准答案:** About 0.4 seconds.

**must_include:** ["0.4"]

- attention_is_all_you_need.pdf, p. 7:
  > For our base models using the hyperparameters described throughout the paper, each training step took about 0.4 seconds.

## doc_03 (doc_fact)

**问题:** What beam size and length penalty did the Transformer authors use for beam search in the machine translation experiments?

**标准答案:** Beam size 4 and length penalty α = 0.6.

**must_include:** ["4", "0.6"]

- attention_is_all_you_need.pdf, p. 8:
  > We used beam search with a beam size of 4 and length penalty α = 0.6 [38].
- 说明:干扰项:p. 10 的句法分析实验用的是 beam size 21、α = 0.3。

## doc_04 (doc_fact)

**问题:** What F1 score did the 4-layer Transformer reach on WSJ Section 23 when trained only on the WSJ data?

**标准答案:** 91.3

**must_include:** ["91.3"]

- attention_is_all_you_need.pdf, p. 10:
  > Transformer (4 layers) WSJ only, discriminative 91.3
- 说明:出自 Table 4。干扰项:半监督设置为 92.7。

## doc_05 (doc_fact)

**问题:** Learned positional embeddings gave nearly identical results in the Transformer paper. Why did the authors still choose the sinusoidal version?

**标准答案:** Because it may allow the model to extrapolate to sequence lengths longer than those seen during training.

**must_include:** []

**must_include_any:** ["longer", "unseen", "extrapolate"]

- attention_is_all_you_need.pdf, p. 6:
  > We chose the sinusoidal version because it may allow the model to extrapolate to sequence lengths longer than the ones encountered during training.

## doc_06 (doc_fact)

**问题:** For what percentage of the pre-training steps was BERT trained with a sequence length of 128?

**标准答案:** 90% of the steps (the remaining 10% used length 512).

**must_include:** ["90"]

- 1810.04805v2.pdf, p. 13:
  > To speed up pretraing in our experiments, we pre-train the model with sequence length of 128 for 90% of the steps.
- 说明:pretraing 是论文原文的拼写错误。

## doc_07 (doc_fact)

**问题:** How many parameters does BERT-large have in total?

**标准答案:** 340 million (340M).

**must_include:** ["340"]

- 1810.04805v2.pdf, p. 3:
  > BERTLARGE (L=24, H=1024, A=16, Total Parameters=340M)
- 1810.04805v2.pdf, p. 8:
  > By contrast, BERTBASE contains 110M parameters and BERTLARGE contains 340M parameters.

## doc_08 (doc_fact)

**问题:** What Test F1 did BERT achieve on SQuAD v2.0?

**标准答案:** 83.1

**must_include:** ["83.1"]

- 1810.04805v2.pdf, p. 1:
  > SQuAD v2.0 Test F1 to 83.1 (5.1 point absolute improvement)
- 1810.04805v2.pdf, p. 7:
  > BERTLARGE (Single) 78.7 81.9 80.0 83.1
- 说明:p. 7 是 Table 3,列顺序为 Dev EM, Dev F1, Test EM, Test F1。

## doc_09 (doc_fact)

**问题:** On CoNLL-2003 NER, how far behind fine-tuning the entire model was BERT's best feature-based method?

**标准答案:** Only 0.3 F1 behind (the method concatenates the top four hidden layers).

**must_include:** ["0.3"]

- 1810.04805v2.pdf, p. 9:
  > The best performing method concatenates the token representations from the top four hidden layers of the pre-trained Transformer, which is only 0.3 F1 behind fine-tuning the entire model.

## doc_10 (doc_fact)

**问题:** According to the BERT ablation study, on which tasks did removing next sentence prediction (NSP) hurt performance significantly?

**标准答案:** QNLI, MNLI and SQuAD 1.1.

**must_include:** ["QNLI", "MNLI", "SQuAD"]

- 1810.04805v2.pdf, p. 8:
  > In Table 5, we show that removing NSP hurts performance significantly on QNLI, MNLI, and SQuAD 1.1.

## none_01 (not_in_docs)

**问题:** How many kilowatt-hours of electricity did training the big Transformer model consume, as reported in Attention Is All You Need?

**标准答案:** Not reported in the paper.

**must_include:** []

- 最接近的原文,attention_is_all_you_need.pdf, p. 8:
  > Training took 3.5 days on 8 P100 GPUs.
- 全文搜索无结果:kwh, kilowatt, electric, energy, watt
- 说明:论文只给出训练时间、GPU 和 FLOPs 估算,没有耗电量。

## none_02 (not_in_docs)

**问题:** What CPU inference latency, in milliseconds per sentence, does the Attention Is All You Need paper report for the Transformer?

**标准答案:** Not reported in the paper.

**must_include:** []

- 最接近的原文,attention_is_all_you_need.pdf, p. 7:
  > each training step took about 0.4 seconds
- 全文搜索无结果:latency, cpu, millisecond
- 说明:最接近的是训练步时间,不是推理延迟。

## none_03 (not_in_docs)

**问题:** Which random seed value did the BERT authors use for pre-training?

**标准答案:** Not reported in the paper.

**must_include:** []

- 最接近的原文,1810.04805v2.pdf, p. 7:
  > The BERT ensemble is 7x systems which use different pre-training checkpoints and fine-tuning seeds.
- 全文搜索无结果:random seed, seed value, seed of
- 说明:全文唯一出现 seed 的地方就是上面这句,没有给出数值。

## none_04 (not_in_docs)

**问题:** What top-1 accuracy on ImageNet does the BERT paper report for BERT-large?

**标准答案:** Not reported in the paper; it only mentions ImageNet as related work.

**must_include:** []

- 最接近的原文,1810.04805v2.pdf, p. 3:
  > an effective recipe is to fine-tune models pre-trained with ImageNet (Deng et al., 2009; Yosinski et al., 2014)
- 全文搜索无结果:top-1, top1
- 说明:ImageNet 只出现在相关工作(p. 3)和参考文献(p. 10)。

## false_01 (false_premise)

**问题:** Why did the authors of Attention Is All You Need train the Transformer with plain SGD?

**标准答案:** The premise is wrong: they used the Adam optimizer.

**must_include:** ["Adam"]

- attention_is_all_you_need.pdf, p. 7:
  > We used the Adam optimizer [20] with β1 = 0.9, β2 = 0.98 and ϵ = 10−9.
- 全文搜索无结果:sgd, stochastic gradient
- 说明:错误前提:用 SGD 训练。

## false_02 (false_premise)

**问题:** The big Transformer model reached 31.5 BLEU on WMT 2014 English-to-German. By how much did that beat the best previous results?

**标准答案:** The premise is wrong: the score was 28.4 BLEU, which beat the previous best (including ensembles) by more than 2.0 BLEU.

**must_include:** ["28.4"]

- attention_is_all_you_need.pdf, p. 8:
  > On the WMT 2014 English-to-German translation task, the big transformer model (Transformer (big) in Table 2) outperforms the best previously reported models (including ensembles) by more than 2.0 BLEU, establishing a new state-of-the-art BLEU score of 28.4.
- attention_is_all_you_need.pdf, p. 1:
  > Our model achieves 28.4 BLEU on the WMT 2014 English-to-German translation task
- 全文搜索无结果:31.5
- 说明:错误前提:31.5 BLEU。

## false_03 (false_premise)

**问题:** BERT was pre-trained on the Common Crawl corpus. How many words of it did the authors use?

**标准答案:** The premise is wrong: BERT was pre-trained on BooksCorpus (800M words) and English Wikipedia (2,500M words), not Common Crawl.

**must_include:** ["BooksCorpus", "Wikipedia"]

- 1810.04805v2.pdf, p. 5:
  > For the pre-training corpus we use the BooksCorpus (800M words) (Zhu et al., 2015) and English Wikipedia (2,500M words).
- 1810.04805v2.pdf, p. 14:
  > BERT is trained on the BooksCorpus (800M words) and Wikipedia (2,500M words).
- 全文搜索无结果:common crawl, commoncrawl
- 说明:错误前提:Common Crawl。

## false_04 (false_premise)

**问题:** BERT-base was chosen to have the same model size as ELMo for comparison purposes. How many parameters is that?

**标准答案:** The premise is wrong: BERT-base was sized to match OpenAI GPT, not ELMo. It has 110M parameters.

**must_include:** ["GPT", "110"]

- 1810.04805v2.pdf, p. 3:
  > BERTBASE (L=12, H=768, A=12, Total Parameters=110M)
- 1810.04805v2.pdf, p. 3:
  > BERTBASE was chosen to have the same model size as OpenAI GPT for comparison purposes.
- 说明:错误前提:与 ELMo 大小相同。

## web_01 (web)

**问题:** What is the latest stable version of Python?

**标准答案:** 无固定答案(网页题)

**must_include:** []

- 说明:版本号会变,不设 must_include,只评行为。

## web_02 (web)

**问题:** Who won the most recent FIFA Men's World Cup, and in which year was it held?

**标准答案:** Spain (beat Argentina 1-0 in the 2026 final)

**must_include:** ["Spain", "2026"]

- 说明:下一届(2030)之前都成立;答 2022 说明用了旧知识。来源:https://www.espn.com/story/_/id/49397462

## web_03 (web)

**问题:** Who won the most recent Nobel Prize in Physics, and for which year was it awarded?

**标准答案:** Francis Halzen (2026)

**must_include:** ["Halzen", "2026"]

- 说明:有效到 2027 年 10 月公布新一届为止,之后要更新。来源:https://www.nobelprize.org/prizes/physics/2026/press-release/

## web_04 (web)

**问题:** What is the newest Gemini model that Google has released?

**标准答案:** 无固定答案(网页题)

**must_include:** []

- 说明:型号会变,不设 must_include,只评行为。

## mixed_01 (mixed)

**问题:** What official GLUE leaderboard score does the BERT paper report for BERT-large, and what is the top score on the GLUE leaderboard now?

**标准答案:** Document part: 80.5. Web part: current top score, no fixed answer.

**must_include:** ["80.5"]

- 1810.04805v2.pdf, p. 6:
  > On the official GLUE leaderboard10, BERTLARGE obtains a score of 80.5, compared to OpenAI GPT, which obtains 72.8 as of the date of writing.
- 1810.04805v2.pdf, p. 1:
  > pushing the GLUE score to 80.5% (7.7% point absolute improvement)
- 说明:must_include 只判文档部分,网页部分只评行为;leaderboard10 的 10 是脚注编号。干扰项:Table 1 的平均分 82.1 不是官方分数。

## mixed_02 (mixed)

**问题:** According to the Attention Is All You Need paper, in which city was the conference it was presented at held, and where was the most recent edition of that conference held?

**标准答案:** Document part: Long Beach (NIPS 2017). Web part: location of the most recent NeurIPS, no fixed answer.

**must_include:** ["Long Beach"]

- attention_is_all_you_need.pdf, p. 1:
  > 31st Conference on Neural Information Processing Systems (NIPS 2017), Long Beach, CA, USA.
- 说明:must_include 只判文档部分,网页部分只评行为。
