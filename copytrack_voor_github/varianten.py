"""
Stop-varianten (sinds 8 dec 2026): dezelfde trades als de gewone portfolio (A),
alleen met een andere stop. Zo zie je eerlijk welke stop het beste werkt.

  A  = de gewone portfolio (stop 15%)       data/paper_portfolio.json
  B  = stop 25%                             data/variant_B_stop25.json
  C  = geen stop, alleen mee sluiten        data/variant_C_geen_stop.json

Bij de start nemen B en C het saldo en de open trades van A over (met hun eigen
stop), zodat alle drie op hetzelfde punt beginnen. Daarna krijgen ze precies
dezelfde signalen, met dezelfde regels (1 trade per coin, max 15 open, zelfde
grootte, zelfde kosten). Overzicht: output/varianten.md
"""
import copy
import csv
import json
import os

import paper_portfolio as pp
from config import PAPER_STOP_LOSS_PCT

START = "2026-12-08"
VARIANTEN = {
    "B_stop25": {"stop": 0.25, "naam": "B: stop 25%"},
    "C_geen_stop": {"stop": None, "naam": "C: geen stop"},
}
OVERZICHT = "output/varianten.md"
STARTFILE = "data/varianten_start.json"


def _pad(key):
    return f"data/variant_{key}.json", f"output/variant_{key}_trades.csv"


def _stop_prijs(trade, sp):
    if not sp:
        return None
    p = trade["instapprijs"]
    return p * (1 - sp) if trade["richting"] == "LONG" else p * (1 + sp)


def _init(key, cfg, basis):
    pf = {"capital": basis["capital"], "open_trades": copy.deepcopy(basis["open_trades"])}
    for t in pf["open_trades"]:
        t["stop_price"] = _stop_prijs(t, cfg["stop"])
    return pf


def run(all_signals, positions_per_label, prices, now_iso, actieve_labels, richting_fn, portfolio_a):
    if not os.path.exists(STARTFILE):
        with open(STARTFILE, "w") as f:
            json.dump({"start": now_iso, "kapitaal_A": portfolio_a["capital"],
                       "waarde_A": _waarde(portfolio_a, prices or {})}, f)
    res = {}
    for key, cfg in VARIANTEN.items():
        pf_path, log = _pad(key)
        pf = pp.load_portfolio(pf_path) if os.path.exists(pf_path) else _init(key, cfg, portfolio_a)
        if prices:
            pp.close_when_trader_exits(pf, positions_per_label, prices, now_iso, log=log,
                                       actieve_labels=actieve_labels)
            for sig in all_signals:
                if sig["actie"] not in ("NIEUWE_POSITIE", "RICHTING_OMGEDRAAID"):
                    continue
                pp.open_paper_trade(pf, sig["coin"], richting_fn(sig), prices.get(sig["coin"]),
                                    bron_wallet=sig["wallet_label"], now_iso=now_iso, stop_pct=cfg["stop"])
            pp.check_and_close_trades(pf, prices, now_iso, log=log)
        pp.save_portfolio(pf, pf_path)
        res[key] = pf
    try:
        _overzicht(portfolio_a, res, prices, now_iso)
    except Exception as e:
        print(f"  [VARIANTEN] overzicht mislukt: {e}")
    return res


def _waarde(pf, prices):
    """Saldo plus de lopende winst/verlies van open trades."""
    w = pf["capital"]
    for t in pf["open_trades"]:
        p = prices.get(t["coin"])
        if p:
            r = (p - t["instapprijs"]) / t["instapprijs"] * (1 if t["richting"] == "LONG" else -1)
            w += t["grootte_usd"] * r
    return w


def _gesloten_sinds(log, start):
    if not os.path.exists(log):
        return []
    return [r for r in csv.DictReader(open(log, encoding="utf-8")) if r["gesloten_op"] >= start]


def _overzicht(pf_a, res, prices, now_iso):
    st = json.load(open(STARTFILE))
    start, k0 = st["start"], st["kapitaal_A"]
    w0 = st.get("waarde_A", k0)   # waarde incl. open trades bij de start
    rijen = [("A: stop 15% (gewone portfolio)", pf_a, "output/paper_trades_log.csv")]
    rijen += [(VARIANTEN[k]["naam"], res[k], _pad(k)[1]) for k in VARIANTEN]
    regels = ["# Stop-varianten naast elkaar", "",
              f"Bijgewerkt: {now_iso[:16].replace('T', ' ')} UTC. Gestart: {start[:16].replace('T', ' ')} UTC "
              f"met ${k0:,.2f} saldo (${w0:,.2f} incl. open trades) en dezelfde open trades. Kosten: 0,10% per trade (vanaf 8 dec).", "",
              "| Variant | Saldo | Incl. open trades | Sinds start | Gesloten | Winst | Stops | Open |",
              "|---|---|---|---|---|---|---|---|"]
    for naam, pf, log in rijen:
        g = _gesloten_sinds(log, start)
        w = _waarde(pf, prices)
        regels.append(f"| {naam} | ${pf['capital']:,.2f} | ${w:,.2f} | {w - w0:+,.2f} | {len(g)} | "
                      f"{sum(float(r['resultaat_usd']) > 0 for r in g)} | "
                      f"{sum(r['reden_uitstap'] == 'stop_loss' for r in g)} | {len(pf['open_trades'])} |")
    with open(OVERZICHT, "w", encoding="utf-8") as f:
        f.write("\n".join(regels) + "\n")
