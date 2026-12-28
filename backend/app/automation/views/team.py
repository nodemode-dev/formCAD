from app.automation import ops
from app.automation.views import local, names

WHATS = ("status", "join", "drawings", "open", "share", "history", "version", "compare", "restore", "reserve", "release", "leave")


def tools() -> list:
    from app.automation.mcp import DOC, _ann, _obj, _result

    def handler(a):
        what = str(a.get("what") or "")
        vals = names.values(a)
        if what == "join":
            return _result(local.json_of("POST", "/api/team/join", body={k: str(vals.get(k) or "") for k in ("url", "token", "user", "fingerprint")}))
        if what == "drawings":
            return _result(local.json_of("POST", "/api/team/docs", body={"url": str(vals.get("url") or "")}))
        if what == "open":
            return _result(local.json_of("POST", "/api/team/open", body={"url": str(vals.get("url") or ""), "doc": str(vals.get("doc") or "")}))
        base = "/api/docs/%s/team" % ops.document(str(a.get("document") or "")).id
        if what == "status":
            return _result(local.json_of("GET", base))
        if what == "share":
            return _result(local.json_of("POST", base + "/share", body={"url": str(vals.get("url") or ""), "name": str(vals.get("name") or "")}))
        if what == "history":
            return _result(local.json_of("GET", base + "/history", params={"before": int(vals.get("before") or 0), "limit": int(vals.get("limit") or 50)}))
        if what == "version":
            return _result(local.json_of("POST", base + "/versions", body={"name": str(vals.get("name") or ""), "note": str(vals.get("note") or "")}))
        if what == "compare":
            return _result(local.json_of("GET", base + "/compare", params={"older": int(vals.get("older", 0)), "newer": int(vals.get("newer", -1))}))
        if what == "restore":
            return _result(local.json_of("POST", base + "/restore", body={"rev": int(vals.get("rev", -1))}))
        if what in ("reserve", "release"):
            return _result(local.json_of("POST", base + "/" + what, body={"ids": [str(i) for i in vals.get("ids") or []]}))
        if what == "leave":
            return _result(local.json_of("POST", base + "/leave", body={}))
        raise ops.OpError("what is one of %s." % ", ".join(WHATS))

    desc = (
        "Work on a drawing, part or project that several people edit at once over the owner's own team server. Your edits are sent to everyone and show as the person's agent. "
        "what 'status' shows the connection, who is here, what they are editing and what is held; 'join' ({url, token, user, fingerprint}) signs in to a server (a token is a secret: use only one the person gave you); "
        "'drawings' ({url}) lists what the project shares; 'open' ({url, doc}) opens one; 'share' ({url, name}) shares the current document; 'history' ({before, limit}) lists changes with their author and time; "
        "'version' ({name, note}) names the present state; 'compare' ({older, newer}) lists what differs between two revisions, or between one and now when newer is left out; 'restore' ({rev}) brings a revision back as one change that can be undone; "
        "'reserve' and 'release' ({ids}: an object's handle, or a building element's id) hold things so nobody else can change them; 'leave' stops sharing. "
        "For 'join' url may also be an invitation (formcad-team:...) that the person gave you; it needs no token or fingerprint and is as secret as a token. "
        "A change to something another person is editing is refused with their name: tell the person, do not work around it."
    )
    schema = _obj({"what": {"type": "string", "enum": list(WHATS)}, "values": {"type": "object"}, "document": DOC}, ["what"])
    return [("team_edit", desc, schema, _ann("Work on a shared drawing", readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True), handler)]
