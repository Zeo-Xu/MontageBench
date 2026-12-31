# MontageBench Dataset Access & Data Use Agreement

MontageBench provides **57 applications** (`6,871` recordings, `11,946` held-out tasks) across two Hugging Face splits so researchers can start immediately and also reproduce full-suite results:

| Split | Apps | Videos | Held-Out Tasks | Coverage | Access |
|---|---:|---:|---:|---|---|
| **Public Split** | 34 | 3,665 | 6,976 | 6 domains · 22 Web, 5 SaaS, 7 Desktop | Direct public download on Hugging Face (governed by [`DATA_LICENSE`](../DATA_LICENSE)) |
| **Research Split (Gated)** | 23 | 3,206 | 4,970 | 6 domains · 4 Web, 13 SaaS, 6 Desktop | Gated on Hugging Face (automatic instant access after submitting affiliation form & accepting the DUA) |
| **Full Suite** | **57** | **6,871** | **11,946** | All 6 domains · 26 Web, 18 SaaS, 13 Desktop | Merge both splits into `staging/` |

Per-application split assignments (`public` / `gated`) are listed in [`staging/APP_INDEX.tsv`](../staging/APP_INDEX.tsv).

---

## Download

```bash
# 1. Public Split (34 apps) — direct public download
huggingface-cli download Hsuchow/MontageBench-Public --repo-type dataset --local-dir ./staging

# 2. Research Split (23 apps, optional for full 57-app evaluation)
# First accept the DUA on https://huggingface.co/datasets/Hsuchow/MontageBench-Research and run `huggingface-cli login`
huggingface-cli download Hsuchow/MontageBench-Research --repo-type dataset --local-dir ./staging
```

Both splits share the same `staging/<app>/` directory structure and work seamlessly with `staging/_runtime/run_eval.py`.

---

## Research Split Data Use Agreement (DUA)

By requesting or using the **23-app Research Split (Gated)**, you confirm that you are affiliated with an academic or research institution and agree to:

1. **Non-Commercial Research & Evaluation Only**: Use the dataset strictly for non-commercial academic research and benchmark evaluation.
2. **No AI Model Training**: Do not use the dataset to train, pre-train, fine-tune, distill, or generate synthetic training data for any AI model.
3. **No Redistribution**: Do not redistribute, mirror, or share the gated split outside your approved research group.

### Access Request Information

When requesting access on [Hsuchow/MontageBench-Research](https://huggingface.co/datasets/Hsuchow/MontageBench-Research) (automatic instant approval upon submitting the gated form), please provide:

- **Full Name**: `<Your Name>`
- **Institutional Email**: `<name@university.edu / research-org>`
- **Affiliation & Research Group**: `<Institution / Lab>`
- **Intended Use**: Brief description of your evaluation study
- **Contact**: `zhouxu0112@gmail.com`
