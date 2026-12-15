# Second-wave launch-quality bot for the pump.fun 6h paper replay.
# Idea: only coins where the creator put real SOL in, a broad set of
# distinct buyers followed, and nobody has started dumping yet.
# Probe first, add once if a fresh wave of buyers confirms, then let a
# hard stop and a trailing exit do the rest. Paper money, deterministic.
import json
import sys
from collections import deque

LAM = 1_000_000_000
MAX_MINTS = 42
MAX_OPEN = 4


def num(v, default=0):
    try:
        return int(v)
    except Exception:
        return default


class Coin:
    __slots__ = ("mint", "creator", "born_slot", "born_ts", "buyers", "sellers",
                 "buy_sol", "sell_sol", "buy_n", "sell_n", "creator_buy",
                 "creator_sold", "biggest_sell", "top_buyer", "per_user",
                 "first_price", "peak_price", "price", "real_sol", "v_sol",
                 "v_tok", "complete", "recent", "entered", "added",
                 "entry_slot", "pos_peak", "exit_sent", "buy_pending", "adds")

    def __init__(self, mint, slot, ts):
        self.mint = mint
        self.creator = None
        self.born_slot = slot
        self.born_ts = ts
        self.buyers = set()
        self.sellers = set()
        self.buy_sol = 0
        self.sell_sol = 0
        self.buy_n = 0
        self.sell_n = 0
        self.creator_buy = 0
        self.creator_sold = False
        self.biggest_sell = 0
        self.top_buyer = 0
        self.per_user = {}
        self.first_price = 0.0
        self.peak_price = 0.0
        self.price = 0.0
        self.real_sol = 0
        self.v_sol = 0
        self.v_tok = 0
        self.complete = False
        self.recent = deque()
        self.entered = False
        self.added = False
        self.entry_slot = 0
        self.pos_peak = 0.0
        self.exit_sent = False
        self.buy_pending = False
        self.adds = 0


class Bot:
    def __init__(self):
        self.coins = {}
        self.cash = 10 * LAM
        self.positions = {}
        self.pending = {}
        self.seq_counter = 0
        self.traded = set()
        self.start_ts = None
        self.slot = 0
        self.equity_peak = 10.0 * LAM
        self.halted = False

    def coin(self, mint, slot, ts):
        c = self.coins.get(mint)
        if c is None:
            c = Coin(mint, slot, ts)
            self.coins[mint] = c
        return c

    def on_event(self, e):
        if not isinstance(e, dict):
            return
        kind = e.get("event")
        mint = e.get("mint")
        if not isinstance(mint, str) or not mint:
            return
        slot = num(e.get("slot"), self.slot)
        ts = num(e.get("timestamp"))
        if ts and self.start_ts is None:
            self.start_ts = ts
        c = self.coin(mint, slot, ts)
        if kind == "CreateEvent":
            c.creator = e.get("creator") or e.get("user")
            c.born_slot = slot
            c.born_ts = ts or c.born_ts
            c.v_sol = num(e.get("virtual_sol_reserves")) or num(e.get("virtual_quote_reserves"))
            c.v_tok = num(e.get("virtual_token_reserves"))
            self.refresh_price(c)
        elif kind == "CompleteEvent":
            c.complete = True
        elif kind == "TradeEvent":
            sol = num(e.get("sol_amount")) or num(e.get("quote_amount"))
            user = e.get("user") or ""
            if c.creator is None and e.get("creator"):
                c.creator = e.get("creator")
            c.v_sol = num(e.get("virtual_sol_reserves")) or num(e.get("virtual_quote_reserves")) or c.v_sol
            c.v_tok = num(e.get("virtual_token_reserves")) or c.v_tok
            c.real_sol = num(e.get("real_sol_reserves")) or num(e.get("real_quote_reserves")) or c.real_sol
            self.refresh_price(c)
            if e.get("is_buy"):
                c.buy_sol += sol
                c.buy_n += 1
                if user:
                    c.buyers.add(user)
                    c.per_user[user] = c.per_user.get(user, 0) + sol
                    if c.per_user[user] > c.top_buyer:
                        c.top_buyer = c.per_user[user]
                if user and user == c.creator:
                    c.creator_buy += sol
            else:
                c.sell_sol += sol
                c.sell_n += 1
                if user:
                    c.sellers.add(user)
                if sol > c.biggest_sell:
                    c.biggest_sell = sol
                if user and user == c.creator:
                    c.creator_sold = True
            c.recent.append((slot, bool(e.get("is_buy")), sol, user))
            while c.recent and c.recent[0][0] < slot - 400:
                c.recent.popleft()

    def refresh_price(self, c):
        if c.v_sol > 0 and c.v_tok > 0:
            c.price = c.v_sol / c.v_tok
            if c.first_price <= 0:
                c.first_price = c.price
            if c.price > c.peak_price:
                c.peak_price = c.price

    def recent_stats(self, c, window):
        buy = sell = 0
        buyers = set()
        for slot, is_buy, sol, user in c.recent:
            if slot < self.slot - window:
                continue
            if is_buy:
                buy += sol
                if user:
                    buyers.add(user)
            else:
                sell += sol
        return buy, sell, len(buyers)

    def elapsed_h(self):
        # timestamps are seconds; fall back to slot age (~0.4s per slot)
        return None

    def quality(self, c, late):
        """Launch-quality score, or None when a veto fires."""
        if c.complete or c.creator_sold or c.entered:
            return None
        age = self.slot - c.born_slot
        if age < 2 or age > (9000 if late else 380):
            return None
        if c.price <= 0 or c.real_sol < int(0.45 * LAM):
            return None
        total = c.buy_sol + c.sell_sol
        if total <= 0:
            return None
        sell_ratio = c.sell_sol / total
        if sell_ratio > (0.38 if late else 0.18):
            return None
        if c.biggest_sell > 0.30 * max(c.buy_sol, 1):
            return None
        if c.buy_sol > 0 and c.top_buyer > 0.50 * c.buy_sol:
            return None
        need_buyers = 6 if late else 7
        if len(c.buyers) < need_buyers or c.buy_n < need_buyers + 1:
            return None
        # creator skin in the game, unless breadth is overwhelming
        if c.creator_buy < int(0.30 * LAM) and len(c.buyers) < 14:
            return None
        if c.first_price > 0:
            multiple = c.price / c.first_price
            if multiple < 1.05 or multiple > 2.6:
                return None
            if c.peak_price > 0 and c.price < 0.62 * c.peak_price:
                return None
        r_buy, r_sell, r_buyers = self.recent_stats(c, 160)
        if r_buy < int(0.45 * LAM) or r_buyers < 4:
            return None
        if r_sell > 0.45 * max(r_buy, 1):
            return None
        score = (len(c.buyers) * 2.0 + c.buy_sol / LAM
                 + min(c.creator_buy / LAM, 2.0) * 3.0
                 + r_buy / LAM * 2.0 - sell_ratio * 12.0)
        return score

    def order(self, side, mint, amount):
        self.seq_counter += 1
        cid = "w%d" % self.seq_counter
        o = {"side": side, "client_id": cid, "mint": mint,
             "max_slippage_bps": 1500 if side == "buy" else 2500}
        if side == "buy":
            o["quote_lamports"] = str(int(amount))
        else:
            o["token_amount"] = str(int(amount))
        self.pending[cid] = o
        return o

    def equity(self):
        eq = float(self.cash)
        for mint, (tokens, _cost) in self.positions.items():
            c = self.coins.get(mint)
            if c is not None and c.price > 0:
                eq += tokens * c.price
        return eq

    def decide(self):
        orders = []
        eq = self.equity()
        if eq > self.equity_peak:
            self.equity_peak = eq
        drawdown = 1.0 - eq / self.equity_peak if self.equity_peak > 0 else 0.0
        if drawdown > 0.14:
            self.halted = True
        # ---- exits and adds on open positions ----
        for mint, (tokens, cost) in list(self.positions.items()):
            c = self.coins.get(mint)
            if c is None or tokens <= 0 or c.exit_sent:
                continue
            if any(o["mint"] == mint and o["side"] == "sell"
                   for o in self.pending.values()):
                continue
            value = tokens * c.price if c.price > 0 else 0.0
            ret = value / cost - 1.0 if cost > 0 else 0.0
            if ret > c.pos_peak:
                c.pos_peak = ret
            held = self.slot - c.entry_slot if c.entry_slot else 0
            r_buy, r_sell, r_buyers = self.recent_stats(c, 160)
            dump = c.creator_sold or (r_sell > r_buy and ret < c.pos_peak - 0.18)
            exit_now = (
                dump
                or ret <= -0.18
                or (c.pos_peak >= 1.0 and ret <= c.pos_peak - 0.45)
                or (c.pos_peak >= 2.2 and ret <= c.pos_peak - 0.55)
                or (held > 3000 and ret < 0.15)
                or held > 11000
                or drawdown > 0.22
            )
            if exit_now and not c.complete:
                orders.append(self.order("sell", mint, tokens))
                c.exit_sent = True
                continue
            # second-wave add: profit plus fresh distinct buyers, once
            if (c.adds < 1 and not c.complete and ret >= 0.30 + 0.45 * c.adds
                    and r_buyers >= 4 and r_sell <= 0.4 * max(r_buy, 1)
                    and not c.creator_sold and not self.halted
                    and not any(o["mint"] == mint and o["side"] == "buy"
                                for o in self.pending.values())):
                cap = c.real_sol // 100
                size = min(int(cap * 0.98), int(self.cash * 0.022))
                if size >= int(0.012 * LAM):
                    orders.append(self.order("buy", mint, size))
                    c.added = True
                    c.adds += 1
        # ---- fresh entries ----
        open_count = len(self.positions) + sum(
            1 for o in self.pending.values() if o["side"] == "buy"
            and o["mint"] not in self.positions)
        if self.halted or open_count >= MAX_OPEN or len(self.traded) >= MAX_MINTS:
            return orders[:16]
        # late-window relaxation only to clear the 20-mint guardrail
        late = len(self.traded) < 24 and self.slot > 0 and self._late()
        ranked = []
        for c in self.coins.values():
            if c.mint in self.positions or c.buy_pending:
                continue
            s = self.quality(c, late)
            if s is not None:
                ranked.append((s, c))
        ranked.sort(key=lambda t: -t[0])
        for _s, c in ranked:
            if open_count >= MAX_OPEN or len(orders) >= 14:
                break
            cap = c.real_sol // 100
            size = min(int(cap * 0.98), int(self.cash * 0.030))
            if size < int(0.012 * LAM):
                continue
            orders.append(self.order("buy", c.mint, size))
            c.entered = True
            c.buy_pending = True
            c.entry_slot = self.slot
            self.traded.add(c.mint)
            open_count += 1
        return orders[:16]

    def _late(self):
        # dev/final windows are 6h; treat the last third as late using
        # event timestamps when present, else never relax early.
        if self.start_ts and self._now_ts:
            return (self._now_ts - self.start_ts) > 4 * 3600
        return False

    _now_ts = 0

    def on_batch(self, batch):
        self.slot = num(batch.get("slot"), self.slot)
        for f in batch.get("fills") or []:
            if isinstance(f, dict):
                self.pending.pop(f.get("client_id"), None)
        account = batch.get("account") or {}
        if isinstance(account, dict):
            self.cash = num(account.get("cash_lamports"), self.cash)
            self.positions = {}
            for p in account.get("positions") or []:
                if isinstance(p, dict) and num(p.get("token_amount")) > 0:
                    self.positions[p.get("mint")] = (
                        num(p.get("token_amount")), num(p.get("cost_lamports")))
        for m in batch.get("marks") or []:
            if isinstance(m, dict) and isinstance(m.get("mint"), str):
                c = self.coin(m["mint"], self.slot, 0)
                c.v_sol = num(m.get("virtual_sol_reserves")) or num(m.get("virtual_quote_reserves")) or c.v_sol
                c.v_tok = num(m.get("virtual_token_reserves")) or c.v_tok
                c.real_sol = num(m.get("real_sol_reserves")) or num(m.get("real_quote_reserves")) or c.real_sol
                self.refresh_price(c)
        for e in batch.get("events") or []:
            try:
                self.on_event(e)
                if isinstance(e, dict) and num(e.get("timestamp")):
                    self._now_ts = max(self._now_ts, num(e.get("timestamp")))
            except Exception:
                continue
        # clear buy_pending once no pending buy remains for that mint
        pending_buys = {o["mint"] for o in self.pending.values()
                        if o["side"] == "buy"}
        for c in self.coins.values():
            if c.buy_pending and c.mint not in pending_buys:
                c.buy_pending = False
                if c.mint not in self.positions:
                    c.entered = False
                    self.traded.discard(c.mint)
        try:
            return self.decide()
        except Exception:
            return []


def main():
    bot = Bot()
    out = sys.stdout
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        if not isinstance(msg, dict):
            continue
        kind = msg.get("type")
        if kind == "hello":
            try:
                bot.cash = num((msg.get("capital") or {}).get("lamports"), bot.cash)
                bot.equity_peak = float(bot.cash)
            except Exception:
                pass
        elif kind == "batch":
            seq = num(msg.get("seq"))
            try:
                orders = bot.on_batch(msg)
            except Exception:
                orders = []
            out.write(json.dumps({"type": "reply", "seq": seq,
                                  "orders": orders}) + "\n")
            out.flush()
        elif kind == "done":
            break


if __name__ == "__main__":
    main()
