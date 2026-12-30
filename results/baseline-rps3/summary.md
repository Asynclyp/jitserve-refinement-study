| Requests/s | Run | System | Token goodput/s | vs vLLM | Requests on time/s | Output tokens/s | Kept up | Latency on time | Throughput on time | Collective on time | Deep research on time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 3 | baseline-rps3 | JITServe | 6,048 | 1.04x | 2.68 | 879 | 98% | 963/1400 | 929/1400 | 664/800 | 53/100 |
| 3 | baseline-rps3 | vLLM | 5,836 | 1.00x | 2.60 | 880 | 98% | 926/1400 | 914/1400 | 672/800 | 47/100 |
