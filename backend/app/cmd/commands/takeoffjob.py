from app.bim import store as bstore
from app.cmd.context import CommandError
from app.cmd.registry import command, executes
from app.review import kept
from app.review import store as S
from app.review import takeoff as T
from app.review import takeoffbid as B
from app.review import takeofffiles as TF
from app.review import takeoffgroups as G
from app.review import takeoffletter as L
from app.review import takeoffmodel as TM
from app.review import takeoffprices as P

GROUP = "building"
FAULTS = (S.ReviewError, KeyError, ValueError, TypeError)
WHAT = ("list", "bid", "file", "file_again", "prices", "price", "price_remove", "price_import", "price_export", "job_prices", "crew", "exchange", "currency", "markups", "alternate", "quote", "quote_edit", "quotes", "ask", "letter", "letter_write", "seen", "summary", "units", "compare", "copy", "export")


def _in(ctx, path) -> str:
    import os

    from app.cmd import barred

    full = os.path.abspath(os.path.expanduser(str(path or "").strip()))
    why = barred.open_refusal(full, ctx.runner)
    if why:
        raise CommandError(why)
    if not os.path.isfile(full):
        raise CommandError("The file was not found.")
    return full


def _out(ctx, path, ext: tuple) -> str:
    from app.cmd import barred
    from app.core.outputs import OutputRefused, checked

    try:
        target = checked(str(path or ""), ext, ext[0])
    except OutputRefused as err:
        raise CommandError(str(err))
    why = barred.path_refusal(target, ctx.runner)
    if why:
        raise CommandError(why)
    return target


@command("takeoffjob", group=GROUP, label="Takeoff and Bid", description="Prices, crews, alternates, quotes, markups, the bid letter and quantities from files for a takeoff. With args what and values: " + ", ".join(WHAT) + ".", menu="BIM > Takeoff > Quantities From File")
def takeoffjob(ctx):
    t = yield ctx.text("DXF, DWG or IFC file to take quantities from")
    if t.kind != "text":
        return
    got = takeoffjob_exec(ctx, {"what": "file", "values": {"path": t.value}})
    ctx.say("%d quantities from %s are in the takeoff." % (len(got["items"]), got["file"]))
    for n in got["notes"]:
        ctx.say(n)


@executes("takeoffjob")
def takeoffjob_exec(ctx, args):
    what, v = str(args.get("what") or "list"), dict(args.get("values") or {})
    if what not in WHAT:
        raise CommandError("what is one of %s." % ", ".join(WHAT))
    R = S.header(ctx.d)
    try:
        out, changed = _do(ctx, R, what, v)
    except FAULTS as err:
        raise CommandError(str(err.args[0]) if isinstance(err, KeyError) and err.args else str(err))
    if changed:
        if not bstore.is_bim(ctx.d):
            bstore.ensure(ctx.d)
        kept.stow(R, ctx.d)
        S.save(ctx.d, R)
    return out


def _export(ctx, R: dict, path: str) -> dict:
    from app.core import pdfwork, reach
    from app.review import pages, takeoffbook

    if not path.lower().endswith(".pdf"):
        return takeoffbook.export(R, path)
    with reach.host(ctx.runner.doc):
        for sid in {x["set"] for x in R["items"] if x.get("set") in R["sets"]}:
            S.file_of(R, sid)
    return pages.apart_many("app.review.takeoffsheets:write", R, path, limit=pdfwork.LONG, doing="Drawing the takeoff sheets", heavy=True)


def _do(ctx, R: dict, what: str, v: dict) -> tuple:
    if what == "list":
        return T.table(R), False
    if what == "bid":
        return T.bid(R), False
    if what == "summary":
        return G.summary(R, str(v.get("by") or "trade")), False
    if what == "compare":
        return TM.compare(T.table(R)["items"]), False
    if what == "copy":
        return T.copy_items(R, v.get("ids") or [], v.get("to") or [], v.get("values")), True
    if what == "export":
        return _export(ctx, R, _out(ctx, v.get("path"), (".xlsx", ".csv", ".pdf"))), False
    if what == "file":
        path = _in(ctx, v.get("path"))
        got = TF.read(path)
        if v.get("look"):
            return {**got, "groups": [{k: x for k, x in g.items() if k != "ids"} for g in got["groups"]]}, False
        return TF.add(R, path, got, v.get("keys")), True
    if what == "file_again":
        name = str(v.get("file") or "")
        if name not in TF.files(R):
            raise KeyError("No quantity comes from %s." % name)
        path = _in(ctx, v.get("path") or TF.files(R)[name])
        return TF.again(R, name, path, TF.read(path)), True
    if what == "prices":
        return P.rows(str(v.get("q") or ""), int(v.get("most") or 200)), False
    if what == "price":
        return P.put(v.pop("name", ""), v, str(v.pop("was", "") or "")), False
    if what == "price_remove":
        return {"removed": P.drop(v.get("names") or [])}, False
    if what == "price_import":
        path = _in(ctx, v.get("path"))
        cur = P.currency(v["currency"]) if v.get("currency") else ""
        more = {"signs": v.get("signs"), "to": str(v.get("to") or ""), "rates": v.get("rates"), "source": str(v.get("source") or "")}
        if v.get("look"):
            return P.read_file(path, cur, **more), False
        return P.import_file(path, cur or str(R.get("currency", "USD")), bool(v.get("replace")), **more), False
    if what == "price_export":
        return P.export_file(_out(ctx, v.get("path"), (".xlsx", ".csv"))), False
    if what == "job_prices":
        dry = bool(v.get("look"))
        return T.from_list(R, v.get("ids"), dry), not dry
    if what == "crew":
        return T.put_crew(R, v), True
    if what == "exchange":
        return P.set_exchange(R, v.get("rates") or {}), True
    if what in ("currency", "units"):
        return T.set_units(R, str(v.get("units") or R.get("take_units") or "metric"), v.get("currency"), v.get("rate")), True
    if what == "markups":
        return {"lines": B.set_lines(R, v.get("lines") or []), "bid": T.bid(R)}, True
    if what == "alternate":
        return B.edit_alternate(R, str(v.pop("name", "")), {**v, **({"name": v["rename"]} if v.get("rename") else {})}), True
    if what == "quote":
        if v.get("path"):
            v = {**B.read_quote(_in(ctx, v.pop("path")), str(v.get("currency") or ""), str(R.get("currency", "USD"))), **v}
        return B.add_quote(R, v), True
    if what == "quote_edit":
        return B.edit_quote(R, str(v.pop("id", "")), v), True
    if what == "quotes":
        return B.compare(R), False
    if what == "ask":
        return B.ask(R, str(v.get("trade") or ""), _out(ctx, v.get("path"), (".xlsx",))), False
    if what == "letter":
        return (L.edit(R, v), True) if v else (L.fields(R), False)
    if what == "letter_write":
        return L.write(R, str(v.get("kind") or "letter"), _out(ctx, v.get("path"), (".pdf", ".docx"))), False
    return T.edit_many(R, v.get("ids") or [r["id"] for r in T.table(R)["items"] if r["unseen"]], {"seen": True}), True
