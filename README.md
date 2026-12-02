# Loafing

A corgi, at rest. A camera looks down on her bed. Every time she settles into a new pose, the site shows it full screen with a name, like "The Midnight Croissant". Swipe up to go back in time, swipe right for Aww, left for Nope.

Status: early preview at https://corgi.fnoufnou.com. The current page is a mock-up with real footage and simulated votes.

## How it works

- The camera records to a QoreWitness box, which seals every 10-minute window on the QoreChain testnet. Every still and loop on the site comes from a sealed clip, so anyone can check that it is original.
- A small local model checks once a minute whether the corgi is in bed and when her pose changes. No paid AI service.
- Each new pose gets a name from a fixed library. Names are never reused within 7 days.

## Layout

- `site/` the web app (static HTML for now). Media files are not in git, they live on the server.
- `tools/` the detector prototype (`probe.py`, `det.py`).

## Licences

- Code: Apache-2.0.
- Footage (stills and loops): CC0. Free to remix, no credit needed.

Stay orange! Powered by QoreWitness · QoreChain.
