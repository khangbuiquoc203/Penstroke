# Fair turns

```bash
uv run python -m proofs.fairness
```

It needs Docker, takes about a minute, and saves [the report](../reports/fairness.json).

One company puts 300 questions in the queue at once. While one worker deals with them, eight at a time, another company asks 20 questions, one every half second. The proof measures how long each of those waits until work on it starts. It passes if the median is under one second.

At the same time, it measures a queue that takes the oldest question first. There, the other company must wait for the whole flood, or the proof has measured nothing.

## Limits

- It measures the time until work starts, not the time until the answer.
- The model is a stand-in that takes 0.4 seconds for each of two calls. When all eight places are taken, the next question waits until one is free, so a slower model makes this wait longer, for everyone.
- Two companies only. With more companies than places that all ask at once, everyone waits.
- It is about places in the queue. How fast a model provider answers one company while another sends it a lot is not measured.
