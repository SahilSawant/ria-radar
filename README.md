# New RIA Radar (working model)

Built from the "New RIA Radar: 90-minute hackathon build plan" doc. Python 3.9+, standard library only.

    python fetch_new_rias.py --contact you@company.com --days 30   # steps 1-2 + people -> data/out/01_raw.csv, 02_candidates.csv
    python rank_and_draft.py                                       # steps 3-5 -> 03..05 CSVs + report.html
    python -m unittest -q

Set ANTHROPIC_API_KEY to use Claude for website extraction and email drafts; without it the script uses keyword
matching and a fixed template. Edit config.json for weights, AUM band, preferred custodians, sender and the
Pravar one-liner (empty = drafts carry a placeholder). Add --only-unseen to skip firms from earlier runs.

Not automated on purpose: email addresses (copy by hand from the firm's site into email / email_source),
sending, and the CAN-SPAM footer. Open question from the doc: confirm IAPD's terms on commercial use before sending.

See [docs/HOW_IT_WORKS.md](docs/HOW_IT_WORKS.md) for the sources and each step.
UI: `python app.py` then open http://127.0.0.1:8765.
