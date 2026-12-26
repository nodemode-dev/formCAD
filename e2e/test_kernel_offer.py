from conftest import READY
from helpers import until


def _engine(page, state, calls):
    def caps(route):
        got = route.fetch()
        body = got.json()
        body["kernel"] = {**body["kernel"], **{k: state[k] for k in ("available", "version", "newer")}}
        route.fulfill(response=got, json=body)

    def act(route):
        name = route.request.url.split("/api/kernel/")[1]
        calls.append(name)
        if name == "install":
            state.update(installing=True, progress=0.3, message="Downloading the kernel.")
        if name == "install/cancel":
            state.update(installing=False, progress=0.0, message="The download was cancelled. Nothing was installed.")
        route.fulfill(json=state)

    page.route("**/api/capabilities", caps)
    page.route("**/api/kernel/**", act)


def test_a_newer_kernel_is_offered_in_view_and_its_download_can_be_stopped(page):
    calls = []
    state = {"available": True, "running": False, "version": "8.0.1", "newer": "8.0.1-9", "installing": False, "progress": 0.0,
             "message": "", "removable": True, "downloadMb": 182, "diskMb": 685}
    _engine(page, state, calls)
    page.evaluate("() => localStorage.removeItem('formCAD.kernelNews')")
    page.reload()
    page.wait_for_selector(READY, timeout=60000)
    notice = page.locator(".cv-toast", has_text="A newer 3D kernel can be downloaded")
    notice.wait_for(state="visible", timeout=10000)
    assert "8.0.1-9 (182 MB)" in notice.inner_text()
    notice.get_by_role("button", name="Update kernel").click()
    going = page.locator(".cv-toast", has_text="The 3D kernel is being downloaded")
    going.wait_for(state="visible", timeout=6000)
    assert calls.count("install") == 1
    going.get_by_role("button", name="Cancel").click()
    stopped = page.locator(".cv-toast", has_text="The download was cancelled")
    stopped.wait_for(state="visible", timeout=6000)
    assert "install/cancel" in calls
    until(lambda: going.count() == 0, 6, what="the notice of the download to go")
    stopped.get_by_role("button", name="Try again").click()
    going.wait_for(state="visible", timeout=6000)
    state.update(installing=False, progress=0.0, message="The kernel could not be installed (no connection). Nothing was installed.")
    page.locator(".cv-toast.is-error", has_text="could not be installed (no connection)").wait_for(state="visible", timeout=6000)
    assert going.count() == 0
    page.reload()
    page.wait_for_selector(READY, timeout=60000)
    page.wait_for_timeout(1500)
    assert notice.count() == 0
