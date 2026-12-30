| Requests/s | Run | System | Token goodput/s | vs vLLM | Requests on time/s | Output tokens/s | Kept up | Latency on time | Throughput on time | Collective on time | Deep research on time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 6 | baseline-rps6-b | JITServe | 3,183 | 3.06x | 1.42 | 933 | 87% | 738/1400 | 514/1400 | 152/800 | 4/100 |
| 6 | baseline-rps6-b | vLLM | 1,041 | 1.00x | 0.39 | 987 | 92% | 153/1400 | 149/1400 | 88/800 | 1/100 |
