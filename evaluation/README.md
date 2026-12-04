# Classifier evaluation

`dataset.jsonl` holds 50 synthetic emails (`id`, `from`, `subject`, `body`, `label`):
17 ACTION, 16 FYI, 17 NOISE. Senders use reserved `.example` domains; no real mail,
names or brands are included. The set was written with LLM assistance, and it is a
development set, not a benchmark.

## Labelling policy

Labels follow the category definitions in `src/emailtriage/classifier.py`:

- **ACTION**: the recipient must respond, decide, pay, sign, review or collect something.
  Direct requests and deadlines count even when automated (a bill due, a password expiring,
  a review requested).
- **FYI**: relevant information with no required step: confirmations, receipts, statements,
  delivered-order notices, shared documents, meeting notes, calendar changes that need no reply.
- **NOISE**: marketing, newsletters, social notifications, surveys, job alerts, and spam or
  phishing-style mail, even when it uses urgent wording ("confirm now", "account suspended").

Deliberate edge cases:

| Id | Case | Label | Reasoning |
|---|---|---|---|
| e22, e30 | Account security alerts | FYI | Per the prompt: they only report activity on the account. |
| e31 | Calendar event moved, "no response required" | FYI | Informational; nothing to accept. |
| e43 | "Confirm your subscription to keep receiving offers" | NOISE | Marketing in a transactional disguise. |
| e49 | "Account will be suspended, click now" | NOISE | Phishing-style spam, not a real obligation. |
| e08 | Corporate password expires in 3 days | ACTION | Requires a task before a deadline. |

## Running

```bash
python -m evaluation.run_eval --backend baseline                       # offline
python -m evaluation.run_eval --backend ollama --model qwen2.5:3b      # needs Ollama
```

Results from the runs quoted in the top-level README are in `results/`.
