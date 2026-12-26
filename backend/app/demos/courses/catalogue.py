from app.demos.courses import agents, building, civil, drafting, paper, parts, printing, pushpull, steel

COURSES = (drafting.COURSE, parts.COURSE, pushpull.COURSE, printing.COURSE, building.COURSE, paper.REVIEW, paper.TAKEOFF, civil.COURSE, steel.COURSE, agents.COURSE)


def course(cid: str):
    return next((c for c in COURSES if c.id == cid), None)


def lesson(cid: str, lid: str):
    c = course(cid)
    return next((l for l in c.lessons if l.id == lid), None) if c else None
