def lisp_line(runner, text: str) -> None:
    if runner.run is None:
        from app.cmd import barred
        from app.lisp import hooks

        why = barred.lisp_refusal(runner)
        if why:
            runner._fail(why)
        else:
            hooks.run_line(runner, text)
        return
    runner._submit(text)
