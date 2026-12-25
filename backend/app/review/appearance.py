from app.review.pdfread import PT_MM, pdf_point

K = 1.0 / PT_MM


def placer(page):
    """For a page of pypdf: turns sheet millimetres into its points, and says how far the page is turned."""
    media, crop = page.mediabox, page.cropbox
    frame = (max(float(media.left), float(crop.left)), max(float(media.bottom), float(crop.bottom)), min(float(media.right), float(crop.right)), min(float(media.top), float(crop.top)))
    turn = int(page.get("/Rotate", 0) or 0) % 360
    return (lambda p: pdf_point(p, frame, turn)), turn
