# Use deterministic TF-IDF clustering for niches in M7

Status: Accepted
Context: M7 must name niches and give the same ids and names for the same cards, whatever order they arrive in. M6 embeddings belong to Member 2 and may change.
Options: (1) TF-IDF plus clustering in pure Python, (2) embeddings from M6, (3) scikit-learn KMeans
Decision: Pure-Python TF-IDF behind the CardClusterer interface.
Why: Deterministic, no extra dependencies, small Docker image. A shuffled-input test shows the ids and names do not change.
Cost: Weaker on synonyms than embeddings. The interface lets us swap later.
AI use: Drafted by AI, options checked and edited by us.
