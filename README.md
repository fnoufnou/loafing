# Loafing

A corgi, at rest. A camera looks down on her bed. Every time she settles into a new pose, the site shows it full screen with a name, like "The Midnight Croissant", a 3-second loop and how long she held it. Swipe up to go back in time. Swipe right or double-tap for Aww.

Live (beta): https://loafing.fnoufnou.com

## How it works

- The camera records to a QoreWitness box, which seals every 10-minute window on the QoreChain testnet. Every still and loop on the site comes from a sealed clip.
- `worker/` runs at home next to the camera. Once a minute it takes one frame, checks whether the corgi is in bed and whether her pose changed (MobileNetV3-small features plus two small linear probes, ONNX Runtime, CPU only). After 5 minutes in a new pose it makes a still, a loop and a name, and syncs the public files to the web server with rsync.
- Names: "The {Adjective} {Noun}" from word lists matched to the pose group (curled up, upright, stretched out), the time of day and night vision. With an `ANTHROPIC_API_KEY` in `worker/.env`, Claude names each still from what it sees, and the word lists are the fallback.
- Each pose links to its original camera minute: an evidence ZIP with the clip and its QoreWitness receipt, ready for the QoreWitness verifier. ZIPs are kept for a year.
- `server/` is a small Node 22 API with no dependencies: the pose feed, Best of, day timelines and Aww votes in SQLite. One vote per device per pose, and you can take it back.
- `site/` is the app: one HTML file, a service worker and a manifest, so it installs to a phone home screen.

## Layout

- `worker/` ingest worker (Python, Docker compose). Copy `.env.example` to `.env`.
- `server/` API (`node server/server.ts`, Node 22.18 or later).
- `site/` web app.
- `deploy/` nginx and systemd files.
- `tools/` model export, training and local preview scripts.

## Licences

- Code: Apache-2.0.
- Footage (stills and loops): CC0. Free to remix, no credit needed.
- Fonts: Fredoka and Plus Jakarta Sans, SIL Open Font License.
- Model: MobileNetV3-small ImageNet weights from torchvision (BSD-3-Clause).

Stay orange! Powered by QoreWitness · QoreChain.
