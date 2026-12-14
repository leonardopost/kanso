---
name: kanso-promote
description: Handle kanso escalations and strategy promotion — read the inbox, deploy paper, record the operator's approval for live capital, demote, and retire. Use when the operator asks what needs attention, wants to go live or paper, sees an inbox entry (`promotable`, `demoted`, `cert_failed`, `misaligned`, `deploy_blocked`, `compose_blocked`, `explored`), or asks about portfolio state.
license: Apache-2.0
metadata:
  version: "0.1"
---

# kanso-promote

## Session start
`kanso inbox` then `kanso status`. Summarise unread entries in one line each. Acknowledge only entries the operator has dealt with: `kanso inbox ack <id>`. Acknowledging is never an approval. An `explored` entry is a draft hypothesis kanso wrote, not a promotion matter: handle it with skill `kanso-hypothesis`.

## Promotion path
- `certified` hypothesis → kanso auto-runs `kanso strat compose` and stops there. Deploy it with `kanso portfolio deploy --stage paper` when the operator asks. `deploy_blocked` means no capital was assignable within `portfolio.yaml` limits: raise stage `capital` or retire something, then deploy again. `compose_blocked` means the passing certificate could not be composed; one that names `book.maintenance_pct` means the version's book fell below the hypothesis's maintenance floor over its certification window: nothing to fund — report the worst ratio and the floor to the operator, whose floor it is.
- `paper → promotable` happens when the plan's paper-stage gates pass (monitor). Inbox kind `promotable`. Every plan carries `paper_forward` and `forward_holdout`; the second judges the paper window — the forward window, which no research or certification run read — only once `resolve` forward errors span the certified value, and **fails, not skips, until then**: read `required_periods` against `periods` and `se_fwd` in its evidence (`kanso monitor run --json`) and report the wait as numbers, with `pass_at_zero` beside a pass. Its evidence also carries `look`, `looks` and `lineage`, a skip's too: which look at the sleeve's forward window this version is, among every version of the lineage a stage ran there and every replay that read it. Report a `promotable` version with "look k of n" beside it; the count moves no verdict, and what it should do to `resolve` or `min_fraction` is the planner's at a replan, never yours. At a low trade rate that wait is long — `kanso cert plan <id>` states it on its `forward` line — and it is the operator's to accept, never yours to shorten: never replan to lower `resolve`. A version whose outcome is `skipped` with `its plan lacks forward_holdout`, or `its plan names` a paper gate without one of its parameters, was planned before the gate was required: tell the operator to run `kanso cert plan <id> --replan`; a version already `promotable` stays so.
- `promotable → live` **requires the operator**: only after they explicitly say to go live in this conversation, run `kanso promote <strategy> --live --as "<operator's name>"`. Exit 4 = `--as` missing. Never pass `--as` on your own initiative; there is no environment fallback by design.
- Demotion is automatic on live-gate failure (inbox kind `demoted`); manual: `kanso demote <strategy>`. Retire: `kanso strat retire <strategy>` or `kanso hyp retire <id>`.

## Portfolio changes
Stage capital, per-strategy capital, limits, the venue overrides and each stage's kill switch live in `portfolio.yaml`. Account type, currency and costs come from the broker behind the stage's execution client, over `[research] account` and `currency` in `kanso.toml`, so they are usually not set at all; `venues.<MIC>` overrides one venue and a hypothesis's `costs` overrides that hypothesis. The one value a broker's declaration does not supply is the spread of a hypothesis without `quote` data, which must be `fixed_bps` on the hypothesis or under `venues.<MIC>.costs`, or `kanso hyp validate` refuses it (exit 3). Changing them changes what future backtests and certificates mean, never what an existing certificate meant, since each records the venue model it was produced under. Edit, then `kanso portfolio deploy --stage <paper|live>` (it refuses over-limit configs and refuses a stage whose kill switch is on). Setting `stages.<s>.kill_switch: true` makes the stage's node cancel, flatten and halt immediately; `daily_loss_kill` sets it automatically; only the operator resets it (`false`, then redeploy). Before a live decision, offer `kanso portfolio show` for what the stages realised, and `kanso replay parity --strategy <id>@<v> --from … --to …` inside the days the stage showed the version (skill `kanso-replay`), which is no look, if the operator wants to see behaviour. A `kanso replay run` over those days, or a range past them, is a counted look at the forward window.

## Rules
- Do not promote to live to "test something"; paper and replay exist for that.
- Report money-related state as numbers from `kanso portfolio show`, never from memory.
