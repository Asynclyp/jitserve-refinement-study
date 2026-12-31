| Requests/s | Run | System | Token goodput/s | vs vLLM | Requests on time/s | Output tokens/s | Kept up | Latency on time | Throughput on time | Collective on time | Deep research on time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 6 | baseline-rps6-a | JITServe | 3,253 | 3.11x | 1.42 | 935 | 52% | 733/1400 | 531/1400 | 144/800 | 5/100 |
| 6 | baseline-rps6-a | vLLM | 1,045 | 1.00x | 0.39 | 967 | 53% | 156/1400 | 151/1400 | 88/800 | 1/100 |
