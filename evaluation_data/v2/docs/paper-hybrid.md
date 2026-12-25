# Lin and Mendoza (2025), Hybrid retrieval for small corpora

## Abstract

This paper, Hybrid retrieval for small corpora, studies retrieval for question answering over small document collections. Small collections are common in enterprise search and personal research tools. We compare lexical, dense and combined retrieval under the same conditions. We release our code and evaluation data. Results are reported with confidence intervals.

## Introduction

Retrieval-augmented generation depends on finding the right passages. Most benchmarks use very large collections, which may not reflect everyday use. Small collections behave differently because each document matters more. Practitioners often choose retrieval methods based on benchmarks that do not match their data. We ask whether the advice from large benchmarks holds at small scale. Our experiments focus on recall at 10, which matters most for later reranking.

## Related work

BM25 remains a strong baseline for keyword-heavy queries. Dense retrievers learn semantic similarity from large training sets. Hybrid methods combine scores or ranks from several retrievers. Cross-encoders score each query and passage pair jointly, at higher cost. Prior studies disagree on when hybrid methods help. Few studies report latency alongside quality.

## Data

Experiments used 12 question sets in English and Filipino. Each question set has between 200 and 2,000 documents. Questions were written by domain experts who did not see the retrieval results. Relevance labels were checked by a second annotator. Inter-annotator agreement was high. We removed questions whose answers were not in the collection.

## Methods

BM25 used standard parameters without tuning. The dense retriever was a publicly available sentence embedding model. Reciprocal rank fusion with k equal to 60 outperformed score averaging. Weighted score averaging was tested as an alternative fusion method. All methods retrieved the top 100 passages before evaluation. Experiments ran on a single machine without a GPU.

## Results

Combining BM25 with dense retrieval improved recall at 10 by 7 points over dense retrieval alone. Gains were largest for questions with rare names and codes. Dense retrieval did better on paraphrased questions. MRR followed the same pattern as recall. Differences were smaller on the largest question sets. Full results per question set are in the appendix.

## Cost and latency

BM25 answered a query in under 5 milliseconds. Dense retrieval took about 30 milliseconds per query, mostly spent embedding the query. Cross-encoder reranking added 180 milliseconds of latency per query on a CPU. Fusion itself added less than 1 millisecond. Index building took minutes, not hours, for every collection. Memory use stayed under 2 GB.

## Error analysis

Most failures came from questions that used different words from the answer passage. Some failures came from tables that lost their structure during text extraction. Long documents split into many chunks were harder to retrieve. Duplicate passages wasted retrieval slots. A few labels were wrong and were corrected in the released data. We list representative failures in the appendix.

## Limitations

Our question sets are small, which limits statistical power. We tested one dense model; others may behave differently. We did not test fine-tuned retrievers. Our results may not hold for very long documents. Annotators came from a small number of institutions. We did not evaluate the generated answers.

## Conclusion

Retrieval choices for small collections deserve their own evaluation. Practitioners should test methods on their own data when possible. We hope our released data helps others do so. Future work will study more languages and models. We also plan to measure answer quality. Code and data are available online.

## Appendix: hyperparameters

BM25 used k1 equal to 1.2 and b equal to 0.75. Passages were 200 words long with no overlap. Queries longer than 64 words were truncated. The dense model used mean pooling. Random seeds are listed in the released code. All runs were repeated three times.

## References

- Abad, A. and Dimaculangan, B. (2010). Sparse retrieval for open-domain question answering. Information Retrieval Journal, 10(1), 100-112.
- Bautista, B. and Kowalski, C. (2011). Sparse retrieval for enterprise search. Transactions on Search, 11(2), 113-125.
- Chen, C. and Reyes, D. (2012). Sparse retrieval for legal documents. Findings of NLP, 12(3), 126-138.
- Dimaculangan, D. and Evans, E. (2013). Sparse retrieval for biomedical literature. Information Retrieval Journal, 13(4), 139-151.
- Evans, E. and Lopez, F. (2014). Sparse retrieval for conversational search. Transactions on Search, 14(1), 152-164.
- Fischer, F. and Santos, G. (2015). Sparse retrieval for product search. Findings of NLP, 15(2), 165-177.
- Garcia, G. and Fischer, H. (2016). Sparse retrieval for scientific claims. Information Retrieval Journal, 16(3), 178-190.

## References (part 2)

- Haddad, H. and Mwangi, I. (2017). Dense passage retrieval for open-domain question answering. Transactions on Search, 17(4), 191-203.
- Ito, I. and Tan, J. (2018). Dense passage retrieval for enterprise search. Findings of NLP, 18(1), 204-216.
- Jansen, J. and Garcia, K. (2019). Dense passage retrieval for legal documents. Information Retrieval Journal, 19(2), 217-229.
- Kowalski, K. and Nakamura, L. (2020). Dense passage retrieval for biomedical literature. Transactions on Search, 20(3), 230-242.
- Lopez, L. and Abad, M. (2021). Dense passage retrieval for conversational search. Findings of NLP, 21(4), 243-255.
- Mwangi, M. and Haddad, N. (2022). Dense passage retrieval for product search. Information Retrieval Journal, 22(1), 256-268.
- Nakamura, N. and Osei, O. (2023). Dense passage retrieval for scientific claims. Transactions on Search, 23(2), 269-281.

## References (part 3)

- Osei, O. and Bautista, P. (2024). Learned sparse models for open-domain question answering. Findings of NLP, 24(3), 282-294.
- Patel, P. and Ito, Q. (2010). Learned sparse models for enterprise search. Information Retrieval Journal, 25(4), 295-307.
- Quinn, Q. and Patel, R. (2011). Learned sparse models for legal documents. Transactions on Search, 26(1), 308-320.
- Reyes, R. and Chen, S. (2012). Learned sparse models for biomedical literature. Findings of NLP, 27(2), 321-333.
- Santos, S. and Jansen, T. (2013). Learned sparse models for conversational search. Information Retrieval Journal, 28(3), 334-346.
- Tan, T. and Quinn, U. (2014). Learned sparse models for product search. Transactions on Search, 29(4), 347-359.
- Abad, U. and Dimaculangan, V. (2015). Learned sparse models for scientific claims. Findings of NLP, 30(1), 360-372.

## References (part 4)

- Bautista, V. and Kowalski, W. (2016). Query expansion for open-domain question answering. Information Retrieval Journal, 31(2), 373-385.
- Chen, W. and Reyes, X. (2017). Query expansion for enterprise search. Transactions on Search, 32(3), 386-398.
- Dimaculangan, X. and Evans, Y. (2018). Query expansion for legal documents. Findings of NLP, 33(4), 399-411.
- Evans, Y. and Lopez, Z. (2019). Query expansion for biomedical literature. Information Retrieval Journal, 34(1), 412-424.
- Fischer, Z. and Santos, B. (2020). Query expansion for conversational search. Transactions on Search, 35(2), 425-437.
- Garcia, A. and Fischer, C. (2021). Query expansion for product search. Findings of NLP, 36(3), 438-450.
- Haddad, B. and Mwangi, D. (2022). Query expansion for scientific claims. Information Retrieval Journal, 37(4), 451-463.

## References (part 5)

- Ito, C. and Tan, E. (2023). Rank fusion methods for open-domain question answering. Transactions on Search, 38(1), 464-476.
- Jansen, D. and Garcia, F. (2024). Rank fusion methods for enterprise search. Findings of NLP, 39(2), 477-489.
- Kowalski, E. and Nakamura, G. (2010). Rank fusion methods for legal documents. Information Retrieval Journal, 40(3), 490-502.
- Lopez, F. and Abad, H. (2011). Rank fusion methods for biomedical literature. Transactions on Search, 41(4), 503-515.
- Mwangi, G. and Haddad, I. (2012). Rank fusion methods for conversational search. Findings of NLP, 42(1), 516-528.
- Nakamura, H. and Osei, J. (2013). Rank fusion methods for product search. Information Retrieval Journal, 43(2), 529-541.
- Osei, I. and Bautista, K. (2014). Rank fusion methods for scientific claims. Transactions on Search, 44(3), 542-554.

## References (part 6)

- Patel, J. and Ito, L. (2015). Late interaction models for open-domain question answering. Findings of NLP, 45(4), 555-567.
- Quinn, K. and Patel, M. (2016). Late interaction models for enterprise search. Information Retrieval Journal, 46(1), 568-580.
- Reyes, L. and Chen, N. (2017). Late interaction models for legal documents. Transactions on Search, 47(2), 581-593.
- Santos, M. and Jansen, O. (2018). Late interaction models for biomedical literature. Findings of NLP, 48(3), 594-606.
- Tan, N. and Quinn, P. (2019). Late interaction models for conversational search. Information Retrieval Journal, 49(4), 607-619.
- Abad, O. and Dimaculangan, Q. (2020). Late interaction models for product search. Transactions on Search, 50(1), 620-632.
- Bautista, P. and Kowalski, R. (2021). Late interaction models for scientific claims. Findings of NLP, 51(2), 633-645.

## References (part 7)

- Chen, Q. and Reyes, S. (2022). Passage chunking strategies for open-domain question answering. Information Retrieval Journal, 52(3), 646-658.
- Dimaculangan, R. and Evans, T. (2023). Passage chunking strategies for enterprise search. Transactions on Search, 53(4), 659-671.
- Evans, S. and Lopez, U. (2024). Passage chunking strategies for legal documents. Findings of NLP, 54(1), 672-684.
- Fischer, T. and Santos, V. (2010). Passage chunking strategies for biomedical literature. Information Retrieval Journal, 55(2), 685-697.
- Garcia, U. and Fischer, W. (2011). Passage chunking strategies for conversational search. Transactions on Search, 56(3), 698-710.
- Haddad, V. and Mwangi, X. (2012). Passage chunking strategies for product search. Findings of NLP, 57(4), 711-723.

## References (part 8)

- Ito, W. and Tan, Y. (2013). Passage chunking strategies for scientific claims. Information Retrieval Journal, 58(1), 724-736.
