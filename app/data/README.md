# Bundled model data

`all-MiniLM-L6-v2-tokenizer.json` is `tokenizer.json` from [sentence-transformers/all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2) at revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`, unchanged and published under the Apache License 2.0. Atlas uses it to count passage tokens without loading the embedding model. Replace it together with `MODEL_REVISION` in `app/embeddings.py`. A test pins its SHA-256.
