# Request arrival times

`AzureLLMInferenceTrace_conv.csv` is the conversation part of Microsoft's
[Azure LLM inference trace 2023](https://github.com/Azure/AzurePublicDataset/blob/master/AzureLLMInferenceDataset2023.md):
19,366 requests to an Azure service over 58 minutes on November 16, 2023. The file is
unmodified. `tools/arrivals.py` uses only its timestamps, scaled to each load.

The trace is by Microsoft, licensed under
[CC-BY 4.0](https://github.com/Azure/AzurePublicDataset/blob/master/LICENSE), and comes
with this paper:

> Pratyush Patel, Esha Choukse, Chaojie Zhang, Aashaka Shah, Íñigo Goiri, Saeed Maleki,
> Ricardo Bianchini. "Splitwise: Efficient Generative LLM Inference Using Phase
> Splitting." ISCA 2024.
