"""Professional visual editing (CLIPFORGE 2.0, Stage 3).

Decisions here, pixels in ``media/render.py``:

* :mod:`.contracts` — validated plans: motion effects, split-screen layout, B-roll placements.
* :mod:`.motion` — eased push-ins and punch-ins with an editorial reason each, and the
  content-aware pacing engine (a visual change every 2.5–5 s where the content calls for it).
* :mod:`.split` — two-person split-screen from the per-source face analysis.
* :mod:`.broll` — B-roll that supports what is being said, from the owner's licensed library.
* :mod:`.plan` — one entry point that builds the visual plan for one render.

Every effect must carry a reason; restraint is enforced (caps on zoom, effect count and B-roll
share), and anything that cannot be rendered reliably on the installed FFmpeg is skipped, never
half-applied.
"""
