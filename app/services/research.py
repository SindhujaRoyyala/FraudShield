"""Facts quoted from the supplied project documents.

Everything here is transcribed from the base paper (Sarwosri et al., IEEE
Access vol. 14, 2026, DOI 10.1109/ACCESS.2026.3699163), the Batch-D1 proposed
solution document and the second-evaluation presentation. These are the
PAPER'S results on ITS dataset — they are shown for context only and are not
measurements of this application's model.
"""

PROJECT_TITLE = "Intelligent Bank Transaction Fraud Detection and Prevention System"

TEAM = {
    "batch": "Batch D1 · Dept. of CSE",
    "guide": "Dr. N. Chandrakala, Professor, Dept. of CSE",
    "members": [
        ("23K91A05L5", "Royyala Sindhuja"),
        ("23K91A05P2", "T. Meenakshi"),
        ("23K91A05Q2", "Thorlikonda Srihari"),
        ("23K91A05R1", "Vattela Akhil"),
    ],
}

BASE_PAPER = {
    "title": "E-Commerce Transaction Fraud Detection Using GNN-Based Feature Embedding and "
             "Machine Learning Methods",
    "authors": "Sarwosri, B. Nuralamsyah, N. R. Kurniadi, A. R. Wahed, S. Rochimah",
    "venue": "IEEE Access, vol. 14, 2026",
    "doi": "10.1109/ACCESS.2026.3699163",
    "dataset": "Kaggle Fraudulent E-commerce Transactions (synthetic): 1,472,952 training records "
               "(200,000 sampled) and 23,634 test records, about 5% fraud",
    "workflow": ["Transaction data", "Graph construction", "GraphSAGE embedding",
                 "Tabular feature combination", "ML classifier", "Fraud / non-fraud"],
}

# Table 12 of the base paper: test-set performance (23,634 transactions).
PAPER_RESULTS = [
    {"scenario": "1 · Tabular only", "model": "ANN", "accuracy": 0.9613, "f1": 0.5300, "pr_auc": 0.5515},
    {"scenario": "1 · Tabular only", "model": "Random Forest", "accuracy": 0.9659, "f1": 0.5736, "pr_auc": 0.5928},
    {"scenario": "1 · Tabular only", "model": "Gradient Boosting", "accuracy": 0.9677, "f1": 0.6066, "pr_auc": 0.6172},
    {"scenario": "2 · GNN end-to-end", "model": "GraphSAGE", "accuracy": 0.9093, "f1": 0.4246, "pr_auc": 0.6058},
    {"scenario": "3 · Hybrid embedding", "model": "ANN", "accuracy": 0.9676, "f1": 0.5841, "pr_auc": 0.5631},
    {"scenario": "3 · Hybrid embedding", "model": "Random Forest", "accuracy": 0.9688, "f1": 0.6091, "pr_auc": 0.6171, "best": True},
    # The paper's text gives this F1 only as "+0.0021 over Scenario 1" (0.6066), hence derived.
    {"scenario": "3 · Hybrid embedding", "model": "Gradient Boosting", "accuracy": 0.9694, "f1": 0.6087, "pr_auc": 0.6051, "derived_f1": True},
]

RESEARCH_GAPS = [
    "Focuses on e-commerce transactions rather than a complete banking transaction application.",
    "Evaluation relies on a synthetic e-commerce dataset.",
    "Evaluates a detection/classification pipeline, not a user-facing transaction response workflow.",
    "No complete Apache Kafka-based real-time banking transaction workflow.",
    "No customer alert and notification flow.",
    "No OTP-based customer verification.",
    "Automatic approval or blocking based on verification is not its focus.",
]

PROPOSED_FEATURES = [
    ("Real-time processing with Apache Kafka",
     "Bank transactions are published to a Kafka topic and consumed the moment they arrive."),
    ("Machine-learning fraud detection",
     "A Random Forest classifier scores every incoming transaction as non-fraud or suspicious."),
    ("Alert and notification system",
     "A suspicious transaction first raises an immediate fraud alert for the customer."),
    ("OTP-based verification",
     "After the alert the transaction is paused and a one-time passcode is issued."),
    ("Automatic approval",
     "Transactions predicted non-fraud are approved and completed with no extra step."),
    ("Blocking on failed verification",
     "A wrong or expired OTP blocks the transaction and no money moves."),
    ("Database storage",
     "Transaction details, predictions, OTP status and outcomes are stored in SQLite."),
    ("End-to-end workflow",
     "Streaming, prediction, alerts, verification, approval/blocking and storage in one flow."),
]

LITERATURE = [
    ("Sarwosri et al., 2026 · base paper",
     "GraphSAGE embeddings combined with Random Forest, ANN and Gradient Boosting. Hybrid Random "
     "Forest: 96.88% accuracy, 60.91% F1, 61.71% PR-AUC. Synthetic dataset; modest gain over tabular ML."),
    ("Cui et al., 2025 · FraudGNN-RL",
     "GNN with Deep Q-Network reinforcement learning for adaptive detection of changing fraud "
     "patterns; the combined approach increases system complexity."),
    ("Becker, 2025 · GNN anomaly detection",
     "GCN, GAT and GRU learn relational and temporal patterns in e-commerce activity; multiple "
     "graph and deep-learning components raise computational cost."),
    ("Khanum et al., 2024 · ML vs. rule-based",
     "SVM compared with rule-based systems: 95% accuracy and 90% F1 for ML, at the cost of more "
     "processing time."),
    ("Mienye & Sun, 2023 · deep ensemble",
     "LSTM, GRU and MLP with SMOTE-ENN for credit-card fraud: 1.000 sensitivity, 0.997 specificity, "
     "1.000 AUC; several models make the approach complex."),
]

# Where this implementation deliberately differs from the supplied documents.
IMPLEMENTATION_NOTES = [
    ("Web stack", "The proposal lists FastAPI + Streamlit. This build follows the implementation "
                  "brief instead: Flask + Jinja templates + Tailwind CSS."),
    ("Dataset", "No banking dataset was supplied, so the default model is trained on synthetic "
                "bank-transaction data generated by the application. Upload a real labelled CSV "
                "from Admin → Model to retrain."),
    ("Kafka", "Transactions always flow through Apache Kafka — the only streaming backend. "
              "The app requires a reachable broker at start-up and does not fall back to an "
              "in-process queue."),
    ("OTP delivery", "No SMS gateway was specified. Codes arrive in the in-app secure inbox "
                     "(simulated SMS) or by e-mail when SMTP is configured."),
    ("Not reproduced", "The base paper's GraphSAGE graph pipeline, Optuna tuning and 5-fold "
                       "cross-validation belong to the existing system and are not part of the "
                       "proposed Random Forest workflow."),
]
