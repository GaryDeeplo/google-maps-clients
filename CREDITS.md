# Credits

## Google Maps Scraper Kit, by Mahan

This project is a modified copy of [Google Maps Scraper Kit](https://github.com/Mahanaicoach/google-maps-scraper-kit)
**version 2.3.2**, by Mahan ([@Mahanaicoach](https://github.com/Mahanaicoach)), released under the MIT License
(see [LICENSE](LICENSE)). The Google Maps engine (`engine/`) and the search script (`scripts/engine.py`,
`scripts/scrape.py` and their tests) are Mahan's work. Mahan does not maintain or endorse this version.

Changed or added here: website status and tool detection (`scripts/solutions.*`), profile, targets, scoring and messages
(`scripts/profil.py`, `score.py`, `signes.json`, `page.py`, `prospecter.py`), the skill and the documentation. Removed: the
web interface, its city and category lists, the Docker setup and the update check.

Later versions of the original kit use another licence (AGPL). None of their code is used here.

## Original design of the job API: gosom/google-maps-scraper

The job API and the CSV column names follow the design of
[gosom/google-maps-scraper](https://github.com/gosom/google-maps-scraper) by Georgios Komninos
([@gosom](https://github.com/gosom)), MIT licensed. None of its code is used here.

## OpenStreetMap

City names are turned into coordinates by [Nominatim](https://nominatim.org/), with data
© [OpenStreetMap contributors](https://www.openstreetmap.org/copyright), ODbL.

## Chrome for Testing

On a machine with no Chrome, Chromium, Edge or Brave, `scripts/engine.py start` downloads Google's
[Chrome for Testing](https://googlechromelabs.github.io/chrome-for-testing/) headless shell, pinned by
version and SHA-256 in `engine/browser.py`. It is Google's build of Chrome, made from the open-source
Chromium project. This repository does not contain or redistribute it: it comes from Google's servers
straight into `.engine/` on your machine, under Google's terms for Chrome (its `ABOUT` file) and the
open-source licenses listed in its `LICENSE.headless_shell` file.

## Website signals adapted from OpenLeadFinder

The `--tech` detection patterns, the intent score and the obfuscated-email patterns in
`scripts/scrape.py`, and its private-address guard, are adapted from OpenLeadFinder, Mahan's
self-hosted lead finder. It is released under the MIT License, Copyright (c) 2026 OpenLeadFinder
contributors, with the license text below.

## MIT License text (OpenLeadFinder)

```
MIT License

Copyright (c) 2026 OpenLeadFinder contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## Optional website rendering: Playwright

The optional website enrichment fallback uses [Microsoft Playwright for Python](https://github.com/microsoft/playwright-python),
licensed under [Apache License 2.0](https://github.com/microsoft/playwright-python/blob/main/LICENSE).
It is installed separately through `requirements-browser.txt`; this repository does not vendor its code
or browser binaries. The default HTTP crawl and Maps engine do not require Playwright.
