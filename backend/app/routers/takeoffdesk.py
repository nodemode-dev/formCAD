from typing import Any, Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.core import outputs, reach
from app.core.outputs import OutputRefused, checked
from app.review import money
from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffbid as B
from app.review import takeofffiles as TF
from app.review import takeoffletter as L
from app.review import takeoffprices as P
from app.routers.review import _source, calc, edit, read

router = APIRouter(tags=["takeoff"])
outputs.EXPECT.setdefault(".docx", ("zip",))


class PriceBody(BaseModel):
    was: str = ""
    name: str
    values: dict[str, Any] = {}


class NamesBody(BaseModel):
    names: list[str]


class FileBody(BaseModel):
    path: str
    currency: str = ""
    replace: bool = False
    dry: bool = False
    signs: dict[str, str] = {}
    to: str = ""
    rates: dict[str, Any] = {}
    source: str = ""


class AgreeBody(BaseModel):
    agree: bool = False


class ListBody(BaseModel):
    ids: list[str] = []
    dry: bool = False


class LinesBody(BaseModel):
    lines: list[dict[str, Any]]


class ValuesBody(BaseModel):
    values: dict[str, Any] = {}


class RatesBody(BaseModel):
    rates: dict[str, Any]


class AskBody(BaseModel):
    trade: str
    path: str


class LetterBody(BaseModel):
    path: str
    kind: str = "letter"


class TakeBody(BaseModel):
    path: str
    keys: Optional[list[str]] = None


class AgainBody(BaseModel):
    file: str
    path: str = ""


def _try(fn):
    try:
        return fn()
    except KeyError as err:
        raise HTTPException(404, str(err.args[0]) if err.args else "Not found.")
    except (S.ReviewError, OutputRefused, ValueError, TypeError) as err:
        raise HTTPException(400, str(err))


def _open(path: str) -> str:
    return _source(path)


@router.get("/review/takeoff/prices")
def prices(q: str = "", most: int = 300) -> dict:
    return P.rows(q, max(0, most))


@router.put("/review/takeoff/prices")
def put_price(body: PriceBody) -> dict:
    return _try(lambda: {"row": P.put(body.name, body.values, body.was)})


@router.post("/review/takeoff/prices/remove")
def drop_prices(body: NamesBody) -> dict:
    return _try(lambda: {"removed": P.drop(body.names)})


@router.post("/review/takeoff/prices/import")
def import_prices(body: FileBody) -> dict:
    path = _open(body.path)

    def run():
        cur = P.currency(body.currency) if body.currency else ""
        more = {"signs": body.signs, "to": body.to, "rates": body.rates, "source": body.source}
        if body.dry:
            got = P.read_file(path, cur, **more)
            return {**got, "rows": got["rows"][:200], "read": len(got["rows"])}
        return P.import_file(path, cur, body.replace, **more)

    return _try(run)


@router.get("/review/takeoff/rates")
def rates() -> dict:
    return money.last()


@router.post("/review/takeoff/rates/online")
def rates_online(body: AgreeBody) -> dict:
    return _try(lambda: money.online(body.agree))


@router.post("/review/takeoff/prices/export")
def export_prices(body: FileBody) -> dict:
    return _try(lambda: P.export_file(checked(body.path, (".xlsx", ".csv"), ".xlsx")))


@router.get("/review/takeoff/crews")
def crews() -> dict:
    return {"crews": P.crews()}


@router.put("/review/takeoff/crews")
def put_crew(body: ValuesBody) -> dict:
    return _try(lambda: {"crew": P.save_crew(body.values), "crews": P.crews()})


@router.delete("/review/takeoff/crews/{name}")
def drop_crew(name: str) -> dict:
    return _try(lambda: P.drop_crew(name) or {"crews": P.crews()})


@router.put("/docs/{doc_id}/review/takeoff/crews")
def job_crew(doc_id: str, body: ValuesBody) -> dict:
    return edit(doc_id, "TAKEOFFCREW", lambda R, d: T.put_crew(R, body.values))


@router.post("/docs/{doc_id}/review/takeoff/prices")
def prices_again(doc_id: str, body: ListBody) -> dict:
    if body.dry:
        return {"result": read(doc_id, lambda R, d: T.from_list(R, body.ids, True))}
    return edit(doc_id, "TAKEOFFPRICES", lambda R, d: T.from_list(R, body.ids))


@router.put("/docs/{doc_id}/review/takeoff/exchange")
def exchange(doc_id: str, body: RatesBody) -> dict:
    return edit(doc_id, "TAKEOFFRATES", lambda R, d: P.set_exchange(R, body.rates))


@router.put("/docs/{doc_id}/review/takeoff/bid/lines")
def bid_lines(doc_id: str, body: LinesBody) -> dict:
    return edit(doc_id, "TAKEOFFBID", lambda R, d: {"lines": B.set_lines(R, body.lines), "bid": T.bid(R)})


@router.patch("/docs/{doc_id}/review/takeoff/alternates/{name}")
def alternate(doc_id: str, name: str, body: ValuesBody) -> dict:
    return edit(doc_id, "TAKEOFFALTERNATE", lambda R, d: B.edit_alternate(R, name, body.values))


@router.get("/docs/{doc_id}/review/takeoff/quotes")
def quotes(doc_id: str) -> dict:
    return read(doc_id, lambda R, d: B.compare(R))


@router.post("/docs/{doc_id}/review/takeoff/quotes")
def add_quote(doc_id: str, body: ValuesBody) -> dict:
    vals = dict(body.values)
    if vals.get("path"):
        path = _open(str(vals.pop("path")))
        cur = read(doc_id, lambda R, d: str(R.get("currency", "USD")))
        vals = {**_try(lambda: B.read_quote(path, str(vals.get("currency") or ""), cur)), **vals}
    return edit(doc_id, "TAKEOFFQUOTE", lambda R, d: B.add_quote(R, vals))


@router.patch("/docs/{doc_id}/review/takeoff/quotes/{qid}")
def edit_quote(doc_id: str, qid: str, body: ValuesBody) -> dict:
    return edit(doc_id, "TAKEOFFQUOTE", lambda R, d: B.edit_quote(R, qid, body.values))


@router.post("/docs/{doc_id}/review/takeoff/quotes/ask")
def ask(doc_id: str, body: AskBody) -> dict:
    path = _try(lambda: checked(body.path, (".xlsx",), ".xlsx"))
    return calc(doc_id, lambda R: B.ask(R, body.trade, path))


@router.get("/docs/{doc_id}/review/takeoff/letter")
def letter(doc_id: str) -> dict:
    return read(doc_id, lambda R, d: {"fields": L.fields(R), "breakdown": list(L.BREAKDOWN)})


@router.put("/docs/{doc_id}/review/takeoff/letter")
def put_letter(doc_id: str, body: ValuesBody) -> dict:
    return edit(doc_id, "TAKEOFFLETTER", lambda R, d: L.edit(R, body.values))


@router.post("/docs/{doc_id}/review/takeoff/letter/export")
def write_letter(doc_id: str, body: LetterBody) -> dict:
    path = _try(lambda: checked(body.path, (".pdf", ".docx"), ".pdf"))
    return calc(doc_id, lambda R: L.write(R, body.kind, path))


@router.post("/review/takeoff/file")
def look_into(body: TakeBody) -> dict:
    path = _open(body.path)
    got = _try(lambda: TF.read(path))
    return {**got, "path": path, "groups": [{k: v for k, v in g.items() if k != "ids"} for g in got["groups"]]}


@router.post("/docs/{doc_id}/review/takeoff/file")
def from_file(doc_id: str, body: TakeBody) -> dict:
    path = _open(body.path)
    got = _try(lambda: TF.read(path))
    return edit(doc_id, "TAKEOFFFILE", lambda R, d: TF.add(R, path, got, body.keys))


@router.post("/docs/{doc_id}/review/takeoff/file/again")
def file_again(doc_id: str, body: AgainBody) -> dict:
    def where(R):
        had = TF.files(R)
        if body.file not in had:
            raise KeyError("No quantity comes from %s." % body.file)
        if body.path:
            return _open(body.path)
        why = reach.linked(had[body.file], reach.HOST.get())
        if why:
            raise S.ReviewError(why)
        return had[body.file]

    path = calc(doc_id, where)
    got = _try(lambda: TF.read(path))
    return edit(doc_id, "TAKEOFFFILE", lambda R, d: TF.again(R, body.file, path, got))
