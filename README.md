# Second-Wave Launch Quality

A deterministic paper-trading bot for the make.fun pump.fun 6-hour replay
sprint. It only probes fresh coins where the creator bought in, many
distinct buyers followed, and sell pressure is still small; it adds once
when a second wave of buyers confirms, and exits on a hard stop, a
trailing give-back, a creator dump, or a time stop. A portfolio drawdown
guard halts new entries. At most 30 coins, at most 4 open at once.

Entry for [Pump.fun 6H Paper Sprint (Dec 15)](https://make.fun/c/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815).

![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815.svg)
![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/sndxbt/makefun-pumpfun-6h-dec15-9d39e815/rank.svg)
![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-15-9d39e815/sndxbt/makefun-pumpfun-6h-dec15-9d39e815/reward.svg)

Run: `python3 main.py` speaking the agent-fun/replay/v2 NDJSON protocol
(hello/batch/done in, one reply per batch out). Paper money only.
