# Data sources and licences

triage's code is MIT. The demo workload data in this folder comes from these sources, under
their own licences. Changes made to each are described in that workload's `DATA.md`.

| Workload | Source | Licence | Attribution |
|---|---|---|---|
| `contracts/` | **CUAD v1**, the Contract Understanding Atticus Dataset: commercial contracts filed with the US SEC. [Hugging Face](https://huggingface.co/datasets/theatticusproject/cuad), [project site](https://www.atticusprojectai.org/cuad) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Hendrycks, Burns, Chen and Ball, *CUAD: An Expert-Annotated NLP Dataset for Legal Contract Review*, NeurIPS 2021. © The Atticus Project. |
| `invoices/` | **Samples of electronic invoices** (synthetic invoices), via the [katanaml-org/invoices-donut-data-v1](https://huggingface.co/datasets/katanaml-org/invoices-donut-data-v1) mirror. [Original](https://data.mendeley.com/datasets/tnj49gpmtz/2) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | Kozłowski, Marek; Weichbroth, Paweł (2021), "Samples of electronic invoices", Mendeley Data, V2, doi: 10.17632/tnj49gpmtz.2 |
| `support-tickets/` | **Synthetic**: written by Claude Sonnet 5.5 for this repo. Only the *structure* (queue names, priority and type mix, typical length) follows [Tobi-Bueck/customer-support-tickets](https://huggingface.co/datasets/Tobi-Bueck/customer-support-tickets); no text from it is included. | MIT, with the rest of this repo | n/a |

The model answers in each `replay.jsonl` were produced by Anthropic's Claude models when
these logs were made (see each `DATA.md`).
