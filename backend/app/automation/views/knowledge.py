from app.automation.ops import OpError


def tools() -> list:
    from app.automation.mcp import _ann, _obj, _result
    from app.knowledge import store as K

    def wrap(fn):
        def run(a):
            try:
                return _result(fn(a))
            except K.KnowledgeError as err:
                raise OpError(str(err))
            except KeyError as err:
                raise OpError(str(err).strip("'\""))
        return run

    search = wrap(lambda a: K.search(str(a.get("query") or ""), str(a.get("space") or ""), int(a.get("limit") or 10)))
    read = wrap(lambda a: K.read(str(a.get("file") or ""), int(a.get("part", -1) if a.get("part") is not None else -1)))
    spaces = wrap(lambda a: K.listing())
    return [
        ("knowledge_search", "Search the practice's own documents that the user put in FormCAD knowledge spaces (folders of PDF, Word, text, Markdown, HTML and DXF files, indexed on this computer only). Returns ranked passages with the file, the page or part, and a snippet with the matched words in brackets. Cite the file and page when you use a passage. Example: {query: 'fire rating corridor doors', limit: 5}.",
         _obj({"query": {"type": "string", "minLength": 1}, "space": {"type": "string", "description": "only this knowledge space"}, "limit": {"type": "integer", "minimum": 1, "maximum": 50}}, ["query"]),
         _ann("Search the practice's documents", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), search),
        ("knowledge_read", "Read the text of a file found with knowledge_search: one part (as given in a search result) or the first 20 parts. Only files inside knowledge spaces can be read. Example: {file: '/path/standards/doors.pdf', part: 3}.",
         _obj({"file": {"type": "string", "minLength": 1}, "part": {"type": "integer", "minimum": 0}}, ["file"]),
         _ann("Read a practice document", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), read),
        ("knowledge_spaces", "List the knowledge spaces the user set up in FormCAD (name, folder, files and parts indexed, unreadable files). Spaces are added and removed by the user in the Knowledge panel.",
         _obj({}), _ann("List knowledge spaces", readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False), spaces),
    ]
