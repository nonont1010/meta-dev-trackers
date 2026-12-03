# Vendored front-end libraries

These files are copied into the repository so the GitHub Pages site does not depend on a third-party CDN at read time.

| File | Upstream | License |
|---|---|---|
| `marked.esm.js` | marked 15.0.12 | MIT, Copyright (c) 2011-2025 Christopher Jeffrey |
| `purify.es.mjs` | DOMPurify 3.2.4 | Mozilla Public License 2.0 or Apache 2.0, (c) Cure53 and other contributors |

`md-viewer.js` is project code. It fetches a relative Markdown file, parses it with marked, and sanitizes the HTML with DOMPurify before inserting it.
