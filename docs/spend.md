# RunPod spend

**State on 29 December 2026, after the training:** no pods, no volumes, nothing is being billed. Balance USD 3.03, so USD 1.03 can still be used above the reserve of USD 2.

**29 December 2026, training.** The A40 (0.59), the A5000 (0.27) and the RTX 3090 (0.50) were all gone when it was time to rent, so it became an RTX 4090. Timed trial: 0.22 s per picture at 1,024 px in full precision, 2 pictures at a time (22.3 of 24 GB; 4 do not fit). Twelve epochs would have cost about USD 3.90, so it runs 10. Worst case, if every time limit is used up: USD 4.45, which leaves USD 2.10.

Read-only check on 27 December 2026: balance **USD 6.59**. No pods and no network volumes in the account. Nothing was created. The owner has since added the `hf_token` secret; a second check at 07:38 showed the same balance, still nothing running, and the A5000 out of stock.

| Pod | Start | Stop | Cost | Balance after |
|---|---|---|---|---|
| `cxr-stoptest`, 2 processors, USD 0.06 per hour | 29 Dec 02:58 UTC | 03:00 UTC, by itself | under 0.01 | 6.59 |
| `cxr-ground`, RTX 4090, USD 0.89 per hour | 29 Dec 03:02 UTC | just before 07:00 UTC, by itself after both halves were copied; deleted a few minutes later | 3.56 (difference in balance, both pods together) | 3.03 |

Secure Cloud prices and stock at that moment:

| Card | USD per hour | Hours that USD 4.59 buys (keeps USD 2 spare, storage not included) | Stock |
|---|---|---|---|
| RTX A5000, 24 GB | 0.27 | 17.0 | low: CA-MTL-1, EU-SE-1, US-IL-1 |
| A40, 48 GB | 0.59 | 7.8 | medium: CA-MTL-1, EU-SE-1 |
| RTX A6000, 48 GB | 0.69 | 6.7 | low: EU-SE-1 only |

Standard network volume: USD 0.09 per GB per month, so 50 GB is USD 4.50 and 25 GB is USD 2.25.

**29 December 2026, read-only:** balance USD 6.59, no pods, no volumes. A40 USD 0.59 per hour, stock low (CA-MTL-1, EU-SE-1). A5000 out of stock. Nothing spent.
