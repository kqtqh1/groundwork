# Ortiz (2024), Dense retrieval is enough

## Abstract

This paper, Dense retrieval is enough, studies retrieval for question answering over small document collections. Small collections are common in enterprise search and personal research tools. We compare lexical, dense and combined retrieval under the same conditions. We release our code and evaluation data. Results are reported with confidence intervals.

## Introduction

Retrieval-augmented generation depends on finding the right passages. Most benchmarks use very large collections, which may not reflect everyday use. Small collections behave differently because each document matters more. Practitioners often choose retrieval methods based on benchmarks that do not match their data. We ask whether the advice from large benchmarks holds at small scale. Our experiments focus on recall at 10, which matters most for later reranking.

## Related work

BM25 remains a strong baseline for keyword-heavy queries. Dense retrievers learn semantic similarity from large training sets. Hybrid methods combine scores or ranks from several retrievers. Cross-encoders score each query and passage pair jointly, at higher cost. Prior studies disagree on when hybrid methods help. Few studies report latency alongside quality.

## Data

The evaluation covered 4 English-only datasets. Each question set has between 200 and 2,000 documents. Questions were written by domain experts who did not see the retrieval results. Relevance labels were checked by a second annotator. Inter-annotator agreement was high. We removed questions whose answers were not in the collection.

## Methods

BM25 used standard parameters without tuning. The dense retriever was a publicly available sentence embedding model. The authors did not test rank fusion methods. Weighted score averaging was tested as an alternative fusion method. All methods retrieved the top 100 passages before evaluation. Experiments ran on a single machine without a GPU.

## Results

Dense retrieval alone matched hybrid retrieval within one point of recall at 10. Gains were largest for questions with rare names and codes. Dense retrieval did better on paraphrased questions. MRR followed the same pattern as recall. Differences were smaller on the largest question sets. Full results per question set are in the appendix.

## Cost and latency

BM25 answered a query in under 5 milliseconds. Dense retrieval took about 30 milliseconds per query, mostly spent embedding the query. Fusion itself added less than 1 millisecond. Index building took minutes, not hours, for every collection. Memory use stayed under 2 GB.

## Error analysis

Most failures came from questions that used different words from the answer passage. Some failures came from tables that lost their structure during text extraction. Long documents split into many chunks were harder to retrieve. Duplicate passages wasted retrieval slots. A few labels were wrong and were corrected in the released data. We list representative failures in the appendix.

## Limitations

Our question sets are small, which limits statistical power. We tested one dense model; others may behave differently. We did not test fine-tuned retrievers. Our results may not hold for very long documents. Annotators came from a small number of institutions. We did not evaluate the generated answers.

## Conclusion

Retrieval choices for small collections deserve their own evaluation. Practitioners should test methods on their own data when possible. We hope our released data helps others do so. Future work will study more languages and models. We also plan to measure answer quality. Code and data are available online.

## Appendix: model details

The dense model has 110 million parameters. Embeddings have 768 dimensions. Passages were truncated at 256 tokens. We used cosine similarity for scoring. Indexes were built with an exact nearest-neighbour search. Training data for the model is described in its model card.

## References

- Abad, A. and Dimaculangan, B. (2010). Dense passage retrieval for open-domain question answering. Information Retrieval Journal, 10(1), 100-112.
- Bautista, B. and Kowalski, C. (2011). Dense passage retrieval for enterprise search. Journal of Machine Learning Methods, 11(2), 113-125.
- Chen, C. and Reyes, D. (2012). Dense passage retrieval for legal documents. Information Retrieval Journal, 12(3), 126-138.
- Dimaculangan, D. and Evans, E. (2013). Dense passage retrieval for biomedical literature. Journal of Machine Learning Methods, 13(4), 139-151.
- Evans, E. and Lopez, F. (2014). Dense passage retrieval for conversational search. Information Retrieval Journal, 14(1), 152-164.
- Fischer, F. and Santos, G. (2015). Dense passage retrieval for product search. Journal of Machine Learning Methods, 15(2), 165-177.

## References (part 2)

- Garcia, G. and Fischer, H. (2016). Dense passage retrieval for scientific claims. Information Retrieval Journal, 16(3), 178-190.
- Haddad, H. and Mwangi, I. (2017). Learned sparse models for open-domain question answering. Journal of Machine Learning Methods, 17(4), 191-203.
- Ito, I. and Tan, J. (2018). Learned sparse models for enterprise search. Information Retrieval Journal, 18(1), 204-216.
- Jansen, J. and Garcia, K. (2019). Learned sparse models for legal documents. Journal of Machine Learning Methods, 19(2), 217-229.
- Kowalski, K. and Nakamura, L. (2020). Learned sparse models for biomedical literature. Information Retrieval Journal, 20(3), 230-242.
- Lopez, L. and Abad, M. (2021). Learned sparse models for conversational search. Journal of Machine Learning Methods, 21(4), 243-255.

## References (part 3)

- Mwangi, M. and Haddad, N. (2022). Learned sparse models for product search. Information Retrieval Journal, 22(1), 256-268.
- Nakamura, N. and Osei, O. (2023). Learned sparse models for scientific claims. Journal of Machine Learning Methods, 23(2), 269-281.
- Osei, O. and Bautista, P. (2024). Query expansion for open-domain question answering. Information Retrieval Journal, 24(3), 282-294.
- Patel, P. and Ito, Q. (2010). Query expansion for enterprise search. Journal of Machine Learning Methods, 25(4), 295-307.
- Quinn, Q. and Patel, R. (2011). Query expansion for legal documents. Information Retrieval Journal, 26(1), 308-320.
- Reyes, R. and Chen, S. (2012). Query expansion for biomedical literature. Journal of Machine Learning Methods, 27(2), 321-333.

## References (part 4)

- Santos, S. and Jansen, T. (2013). Query expansion for conversational search. Information Retrieval Journal, 28(3), 334-346.
- Tan, T. and Quinn, U. (2014). Query expansion for product search. Journal of Machine Learning Methods, 29(4), 347-359.
- Abad, U. and Dimaculangan, V. (2015). Query expansion for scientific claims. Information Retrieval Journal, 30(1), 360-372.
- Bautista, V. and Kowalski, W. (2016). Rank fusion methods for open-domain question answering. Journal of Machine Learning Methods, 31(2), 373-385.
- Chen, W. and Reyes, X. (2017). Rank fusion methods for enterprise search. Information Retrieval Journal, 32(3), 386-398.
- Dimaculangan, X. and Evans, Y. (2018). Rank fusion methods for legal documents. Journal of Machine Learning Methods, 33(4), 399-411.

## References (part 5)

- Evans, Y. and Lopez, Z. (2019). Rank fusion methods for biomedical literature. Information Retrieval Journal, 34(1), 412-424.
- Fischer, Z. and Santos, B. (2020). Rank fusion methods for conversational search. Journal of Machine Learning Methods, 35(2), 425-437.
- Garcia, A. and Fischer, C. (2021). Rank fusion methods for product search. Information Retrieval Journal, 36(3), 438-450.
- Haddad, B. and Mwangi, D. (2022). Rank fusion methods for scientific claims. Journal of Machine Learning Methods, 37(4), 451-463.
- Ito, C. and Tan, E. (2023). Late interaction models for open-domain question answering. Information Retrieval Journal, 38(1), 464-476.
- Jansen, D. and Garcia, F. (2024). Late interaction models for enterprise search. Journal of Machine Learning Methods, 39(2), 477-489.

## References (part 6)

- Kowalski, E. and Nakamura, G. (2010). Late interaction models for legal documents. Information Retrieval Journal, 40(3), 490-502.
- Lopez, F. and Abad, H. (2011). Late interaction models for biomedical literature. Journal of Machine Learning Methods, 41(4), 503-515.
- Mwangi, G. and Haddad, I. (2012). Late interaction models for conversational search. Information Retrieval Journal, 42(1), 516-528.
- Nakamura, H. and Osei, J. (2013). Late interaction models for product search. Journal of Machine Learning Methods, 43(2), 529-541.
- Osei, I. and Bautista, K. (2014). Late interaction models for scientific claims. Information Retrieval Journal, 44(3), 542-554.
- Patel, J. and Ito, L. (2015). Passage chunking strategies for open-domain question answering. Journal of Machine Learning Methods, 45(4), 555-567.

## References (part 7)

- Quinn, K. and Patel, M. (2016). Passage chunking strategies for enterprise search. Information Retrieval Journal, 46(1), 568-580.
- Reyes, L. and Chen, N. (2017). Passage chunking strategies for legal documents. Journal of Machine Learning Methods, 47(2), 581-593.
- Santos, M. and Jansen, O. (2018). Passage chunking strategies for biomedical literature. Information Retrieval Journal, 48(3), 594-606.
- Tan, N. and Quinn, P. (2019). Passage chunking strategies for conversational search. Journal of Machine Learning Methods, 49(4), 607-619.
- Abad, O. and Dimaculangan, Q. (2020). Passage chunking strategies for product search. Information Retrieval Journal, 50(1), 620-632.
- Bautista, P. and Kowalski, R. (2021). Passage chunking strategies for scientific claims. Journal of Machine Learning Methods, 51(2), 633-645.
