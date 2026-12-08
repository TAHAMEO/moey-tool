# Relay Creative — portfolio site

A single-page portfolio (plain HTML/CSS/JS, no build step). Open `index.html` in a browser, or deploy the `portfolio/` folder as a static site (on Vercel set **Root Directory** to `portfolio`).

## Before going live: contact details

The contact details in `index.html` are placeholders. Search and replace:

| Placeholder | What it is |
|---|---|
| `hello@relaycreative.com` / `hello<br>@relaycreative.com` | Studio email (shown in the blue card, the Studio tab and the footer) |
| `https://wa.me/000000000000` | WhatsApp link (country code + number, digits only) |
| `+1 000 000 0000` | Phone number shown in the footer |
| `https://instagram.com/` | Studio Instagram profile |

## What's where

- `assets/brand/` — logo (`logo.svg`) and mark (`logo-mark.svg`); `assets/favicon.svg` is the mark.
- `assets/work/` — photos, carousel slides, posters and the content calendar (WebP; `-sm` files are thumbnails, full size opens in the viewer).
- `assets/reels/` — reels compressed to 540×960 MP4 with a poster frame each.

Gallery items, carousels, reels and posters each carry a title and description in their `data-title` / `data-desc` attributes; the same text is used in the full-screen viewer.
