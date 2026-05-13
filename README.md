# Bardia Tech Support Website

A polished static website + PWA for a local tech support service in Brossard / Montréal.

## What is included

- `index.html` — website structure
- `styles.css` — responsive dark premium design
- `script.js` — mobile menu + local form saving
- `manifest.webmanifest` — PWA metadata
- `sw.js` — basic offline cache
- `assets/` — app icon / favicon

## How to test locally on a computer

Open `index.html` in a browser.

For full PWA/service-worker testing, run a small local server from this folder:

```bash
python -m http.server 8000
```

Then open:

```text
http://localhost:8000
```

## How to test on iPhone

Fastest path:

1. Upload this folder to Netlify, Vercel, GitHub Pages, or any static hosting.
2. Open the live link on iPhone Safari.
3. Tap Share.
4. Tap **Add to Home Screen**.
5. Open it like an app.

## Important before public launch

- Replace `your-email@example.com` in `index.html`.
- Replace `+10000000000` in `index.html`.
- Edit prices.
- Connect the booking form to a real provider:
  - Formspree
  - Netlify Forms
  - Google Forms
  - A custom backend
- Add real photos/projects if you have them.

## Notes

The booking form currently saves requests only in the visitor's browser using `localStorage`.
That is good for testing, but not enough for real customer messages.
