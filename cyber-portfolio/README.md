# Cyber security portfolio

A single-page portfolio (plain HTML/CSS/JS, no build step) in the same layout as the reference site, with a cyber theme: boot screen, matrix rain, decoding labels, a custom cursor and an interactive terminal.

Open `index.html` in a browser, or deploy this folder as a static site (on Vercel set **Root Directory** to `cyber-portfolio`).

## Make it yours

Personal details are placeholders. In `index.html` search and replace:

| Placeholder | What it is |
|---|---|
| `Your Name` | Full name (title, about, resume, footer, terminal) |
| `yourname` | Short handle used in the logo (`yourname.sec`) and the terminal prompt |
| `you@example.com`, `you<br>@example.com` | Email |
| `https://wa.me/000000000000`, `+00 000 0000000` | WhatsApp link and phone |
| `Your City`, `Your University` | Location and university |
| `https://www.linkedin.com/`, `https://github.com/` | Profile links |

The same values are also in `window.SITE = {...}` near the bottom of `index.html` (used by the terminal).

**Check the claims before publishing.** The numbers (50+ vulnerabilities, 3+ years, 20+ CTFs), the certifications (CEH, Security+, eJPT), the experience cards and the five projects are sample content. Replace them with real ones or remove them.

## Images

- `assets/person.webp` — the portrait with its background removed.
- `assets/img/` — project and writeup photos from Unsplash (free to use under the Unsplash License).
