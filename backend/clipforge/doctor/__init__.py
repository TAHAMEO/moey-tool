"""Clip Doctor (0.8.8): brings Shorts that got stuck back to life.

Every clipping tool makes new clips. This one looks at the ones already posted:

1. ``service.scan``: which Shorts of the connected channel got stuck, against the channel's own usual views;
2. ``curve``: from YouTube's audience-retention report, the exact seconds where people left;
3. ``diagnose``: what was said there, and the likely reason;
4. ``diagnose.repair``: a new cut of the same clip: the part people left at goes, the strongest line comes first;
5. the owner looks at it, changes it if they like, and posts it. Nothing is posted, hidden or deleted by itself;
6. ``service.compare``: the old one and the new one over the same first days.

It reads numbers and words and renders one short clip, so it runs on an ordinary computer: no graphics card,
no AI model and no server. Where YouTube gives no report (few views), it says so and reads the words only.
"""
