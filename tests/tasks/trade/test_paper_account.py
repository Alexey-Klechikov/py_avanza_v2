import json
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import MagicMock, patch

from avanza.constants import OrderType

from apis.avanza.operators.models.position import Quote
from services.ta.strategies.models.signal import Signal
from services.trading.tracked_position import ExitLevels
from tasks.trade import paper_account, states
from tasks.trade.models import Direction
from tasks.trade.paper_account import PaperAccount

BAR = datetime(2026, 12, 22, 16, 14)


class Test_PaperAccount(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.logs = Path(directory.name)

        self.instrument = MagicMock()
        self._quote(bid=9.98, ask=10.0)
        for patched in (
            patch.object(paper_account, "LOGS_DIR", self.logs),
            patch.object(paper_account, "Instrument", return_value=self.instrument),
            patch.object(states, "Instrument", return_value=self.instrument),
            patch.object(states, "DRY_RUN", False),
            patch.object(states, "sleep"),
        ):
            patched.start()
            self.addCleanup(patched.stop)

        orderbook = MagicMock(id="1", type="WARRANT", leverage=10.0, sell=10.0)
        orderbook.name = "TURBO L TESLA AVA 868"
        self.watchlists = MagicMock()
        self.watchlists.preferred_instrument.get.side_effect = {"BULL": orderbook, "BEAR": None}.get
        self.account = self._account()

    def _account(self) -> PaperAccount:
        return PaperAccount(self.watchlists, MagicMock(bull_above=13.5, bear_below=-12.5))

    def _quote(self, bid: float | None, ask: float | None) -> None:
        self.instrument.get_quote.return_value = Quote(buy=bid, sell=ask)
        self.instrument.get_buy_price.return_value = bid
        self.instrument.get_sell_price.return_value = ask

    def _trade(self, levels: ExitLevels) -> states.Trade:
        return states.Trade(orders=self.account, portfolio=self.account, watchlists=self.watchlists, levels=levels)

    def _journal(self) -> dict:
        (path,) = self.logs.glob("*.json")
        (line,) = path.read_text().splitlines()
        return json.loads(line)

    def _buy(self, levels: ExitLevels) -> states.Trade:
        trade = self._trade(levels)
        trade.buy(Direction.BULL, underlying_price=400)
        trade.take_profit(Direction.BULL, underlying_price=400)
        return trade

    def test_live_loop_steps_buy_at_the_ask_and_sell_at_the_bid(self):
        trade = self._buy(ExitLevels())
        self._quote(bid=10.4, ask=10.42)
        trade.sell(Direction.BULL)

        (deal,) = self._journal()["deals"]
        assert (deal["buy_price"], deal["sell_price"], deal["volume"]) == (10.0, 10.4, 150)
        assert deal["result"] == 60.0 and deal["exit_reason"] == "sell"
        assert deal["instrument"]["direction"] == "BULL"
        assert self.account.positions == [] and self.account.active_order is None

    def test_take_profit_rests_until_the_bid_reaches_it(self):
        self._buy(ExitLevels(take_profit=0.15))
        assert self._journal()["active_order"]["price"] == 11.5

        self._quote(bid=11.49, ask=11.51)
        self.account.reload_positions()
        assert self.account.positions

        self._quote(bid=11.6, ask=11.62)
        self.account.reload_positions()

        (deal,) = self._journal()["deals"]
        assert deal["sell_price"] == 11.5 and deal["exit_reason"] == "take_profit"

    def test_holding_time_exit_replaces_the_take_profit(self):
        trade = self._buy(ExitLevels(take_profit=0.15, hold_bars=2))
        trade.stop_loss(Direction.BULL, underlying_price=400, bar_time=BAR)
        trade.stop_loss(Direction.BULL, underlying_price=400, bar_time=BAR + timedelta(minutes=2))

        (deal,) = self._journal()["deals"]
        assert deal["sell_price"] == 9.98 and deal["exit_reason"] == "holding_time"

    def test_unquoted_position_stays_open(self):
        trade = self._buy(ExitLevels())
        self._quote(bid=None, ask=None)
        trade.sell(Direction.BULL)

        assert self.account.positions and self._journal()["deals"][0]["closed_at"] is None

    def test_restarted_loop_resumes_the_session(self):
        self._buy(ExitLevels(take_profit=0.15))

        resumed = self._account()
        resumed.reload_positions()

        assert resumed.acquired_instrument.BULL and resumed.active_order
        assert resumed.active_order.side == OrderType.SELL and resumed.active_order.price == 11.5

    def test_every_bar_is_journaled_with_its_signal_and_holding_state(self):
        self.account.record_bar(BAR, close=400.0, score=1.0, signal=None)
        self._buy(ExitLevels())
        self.account.record_bar(BAR + timedelta(minutes=2), close=401.0, score=20.0, signal=Signal.LONG)

        journal = self._journal()
        assert (journal["bull_above"], journal["bear_below"]) == (13.5, -12.5)
        assert [(bar["signal"], bar["is_position_held"]) for bar in journal["bars"]] == [(None, False), ("LONG", True)]
        assert datetime.fromisoformat(journal["bars"][0]["bar_start"]).tzinfo is not None

    def test_finished_day_drops_an_unfilled_order(self):
        self.account.place("1", "TURBO L TESLA AVA 868", OrderType.BUY, price=9.0, volume=10, caller="buy")
        self.account.finish_day()

        assert self._journal()["active_order"] is None and self._journal()["deals"] == []
