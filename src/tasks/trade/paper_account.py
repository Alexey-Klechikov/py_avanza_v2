import os
from datetime import date, datetime
from pathlib import Path

from avanza.constants import InstrumentType, OrderType
from pydantic import BaseModel, Field

from apis.avanza.operators.instrument import Instrument
from apis.avanza.operators.models.position import Instrument as PositionInstrument
from apis.avanza.operators.models.position import Performance, Position, Quote
from apis.avanza.operators.portfolio import AcquiredInstrument
from apis.avanza.operators.watchlists import Watchlists
from config import SETTINGS
from services.ta.strategies.models.signal import Signal
from tasks.shared.weighted_model import WeightedModel
from tasks.trade.models import Direction
from utils.logger.operators import get_logger

log = get_logger()

LOGS_DIR = Path(__file__).resolve().parents[2] / "logs"


class PaperInstrument(BaseModel, frozen=True):
    id: str
    name: str
    type: str
    direction: Direction
    leverage: float


class PaperOrder(BaseModel):
    """A resting limit order; `reason` is the Trade step that placed it."""

    side: OrderType
    instrument: PaperInstrument
    price: float
    volume: int
    reason: str


class PaperDeal(BaseModel):
    """One simulated position; the closing fields stay None while it is open. Amounts are in SEK."""

    instrument: PaperInstrument
    volume: int
    opened_at: datetime
    buy_price: float
    closed_at: datetime | None = None
    sell_price: float | None = None
    exit_reason: str | None = None
    result: float | None = None
    capital_return: float | None = None


class PaperBar(BaseModel):
    """The score on one completed 2m bar of the underlying. A signal on a bar with `is_position_held` is ignored."""

    bar_start: datetime
    close: float
    score: float
    signal: Signal | None
    is_position_held: bool


class PaperDay(BaseModel):
    """The journal of one session, read by the home lab UI: keep the field names stable."""

    session: date
    capital: int
    bull_above: float
    bear_below: float
    active_order: PaperOrder | None = None
    deals: list[PaperDeal] = Field(default_factory=list)
    bars: list[PaperBar] = Field(default_factory=list)


class PaperAccount:
    """Stands in for Orders and Portfolio while SETTINGS.LIVE_ORDERS is off, so the live loop runs unchanged on paper.

    Orders fill at their limit once the instrument's real Avanza quote reaches it, checked whenever positions are
    reloaded. Every deal gets the same SETTINGS.PAPER_CAPITAL, so losses never stop the journal. Each change is saved
    to the session's journal file, from which a restarted loop resumes. Nothing here can reach the real account.
    """

    def __init__(self, watchlists: Watchlists, model: WeightedModel) -> None:
        self.positions: list[Position] = []
        self.acquired_instrument = AcquiredInstrument()
        self.total_value = SETTINGS.PAPER_CAPITAL
        self.buying_power = SETTINGS.PAPER_CAPITAL

        self._watchlists = watchlists
        self._day = _load_or_start_day(model)

    @property
    def active_order(self) -> PaperOrder | None:
        return self._day.active_order

    def reload_active(self) -> None:
        """Nothing to fetch: the account itself holds the only active order."""

    def reload_balance(self) -> None:
        """Nothing to fetch: the capital per deal is fixed."""

    def reload_positions(self, caller: str = "") -> None:
        """Fill the active order if the current quote reaches it, then rebuild the held position."""
        self.positions = []
        self.acquired_instrument = AcquiredInstrument()

        quoted = self.active_order or self._open_deal()
        if quoted is None:
            return

        quote = Instrument(quoted.instrument.id, quoted.instrument.type).get_quote()
        if quote is None:
            raise ValueError(f"No quote for {quoted.instrument.name}")

        self._fill_active_order(quote)
        open_deal = self._open_deal()
        if open_deal is None:
            return

        position = _to_position(open_deal, quote)
        self.positions = [position]
        setattr(self.acquired_instrument, open_deal.instrument.direction.value, position)

    def place(
        self,
        order_book_id: str,
        instrument_name: str,
        order_type: OrderType,
        price: float | None,
        volume: int,
        caller: str = "",
    ) -> None:
        if not price:
            log.warning(f"[PAPER] No price set for order: {instrument_name} {order_type.value}")
            return

        self._day.active_order = PaperOrder(
            side=order_type,
            instrument=self._instrument(order_book_id),
            price=price,
            volume=volume,
            reason=caller,
        )
        self._save()
        log.info(f"[PAPER] [{caller}] Order placed: {order_type.value} {instrument_name} {price}")

    def delete_all(self, caller: str = "") -> None:
        if self.active_order is None:
            return

        self._day.active_order = None
        self._save()

    def record_bar(self, bar_start: datetime, close: float, score: float, signal: Signal | None) -> None:
        self._day.bars.append(
            PaperBar(
                bar_start=bar_start.astimezone(),
                close=close,
                score=score,
                signal=signal,
                is_position_held=bool(self.positions),
            ),
        )
        self._save()

    def finish_day(self) -> None:
        """Drop an order left unfilled and log the session's result."""
        self.delete_all()
        closed_results = [deal.result for deal in self._day.deals if deal.result is not None]
        if len(closed_results) < len(self._day.deals):
            log.warning("[PAPER] A position is still open; its deal stays without a result")

        log.info(f"[PAPER] Session: {len(closed_results)} deal(s), result {round(sum(closed_results))} SEK")

    def _open_deal(self) -> PaperDeal | None:
        """At most one deal is open: the loop sells the held direction before it buys another."""
        return next((deal for deal in self._day.deals if deal.closed_at is None), None)

    def _instrument(self, order_book_id: str) -> PaperInstrument:
        open_deal = self._open_deal()
        if open_deal and open_deal.instrument.id == order_book_id:
            return open_deal.instrument

        for direction in Direction:
            orderbook = self._watchlists.preferred_instrument.get(direction.value)
            if orderbook and orderbook.id == order_book_id:
                return PaperInstrument(
                    id=orderbook.id,
                    name=orderbook.name,
                    type=orderbook.type,
                    direction=direction,
                    leverage=orderbook.leverage,
                )

        raise ValueError(f"Instrument {order_book_id} is neither held nor preferred by the watchlists")

    def _fill_active_order(self, quote: Quote) -> None:
        order = self.active_order
        if order is None or not _is_filled(order, quote):
            return

        now = datetime.now().astimezone()
        open_deal = self._open_deal()
        if order.side == OrderType.BUY:
            self._day.deals.append(
                PaperDeal(instrument=order.instrument, volume=order.volume, opened_at=now, buy_price=order.price),
            )
        elif open_deal:
            open_deal.closed_at = now
            open_deal.sell_price = order.price
            open_deal.exit_reason = order.reason
            open_deal.result = round((order.price - open_deal.buy_price) * open_deal.volume, 2)
            open_deal.capital_return = order.price / open_deal.buy_price - 1

        self._day.active_order = None
        self._save()
        log.info(f"[PAPER] [{order.reason}] Order filled: {order.side.value} {order.instrument.name} {order.price}")

    def _save(self) -> None:
        """One line per file, so the files of a month concatenate to JSON Lines. Replaced atomically: the UI may
        read at any moment."""
        path = _journal_path(self._day.session)
        path.parent.mkdir(exist_ok=True)
        partial_path = path.with_suffix(".partial")
        partial_path.write_text(self._day.model_dump_json() + "\n")
        os.replace(partial_path, path)


def _journal_path(session: date) -> Path:
    return LOGS_DIR / f"paper_live_{SETTINGS.NAME}_{session}.json"


def _load_or_start_day(model: WeightedModel) -> PaperDay:
    session = date.today()
    path = _journal_path(session)
    if path.exists():
        return PaperDay.model_validate_json(path.read_bytes())

    return PaperDay(
        session=session,
        capital=SETTINGS.PAPER_CAPITAL,
        bull_above=model.bull_above,
        bear_below=model.bear_below,
    )


def _is_filled(order: PaperOrder, quote: Quote) -> bool:
    if order.side == OrderType.BUY:
        return quote.sell is not None and quote.sell <= order.price

    return quote.buy is not None and quote.buy >= order.price


def _to_position(deal: PaperDeal, quote: Quote) -> Position:
    acquired_value = deal.buy_price * deal.volume

    return Position(
        instrument=PositionInstrument(
            id=deal.instrument.id,
            type=InstrumentType[deal.instrument.type],
            name=deal.instrument.name,
        ),
        quote=quote,
        volume=deal.volume,
        value=(quote.buy or deal.buy_price) * deal.volume,
        acquired_price=deal.buy_price,
        acquired_value=acquired_value,
        performance=Performance(percent=None, value=None),
    )
