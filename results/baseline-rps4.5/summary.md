| Requests/s | Run | System | Token goodput/s | vs vLLM | Requests on time/s | Output tokens/s | Kept up | Latency on time | Throughput on time | Collective on time | Deep research on time |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 4.5 | baseline-rps4.5 | JITServe | 4,103 | 2.32x | 1.97 | 1,011 | 90% | 769/1400 | 692/1400 | 384/800 | 13/100 |
| 4.5 | baseline-rps4.5 | vLLM | 1,771 | 1.00x | 0.70 | 988 | 96% | 253/1400 | 250/1400 | 184/800 | 2/100 |
