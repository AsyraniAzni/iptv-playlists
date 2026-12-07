# IPTV Playlists — verified, segregated by country and genre

Public M3U playlists for Fermata Auto, VLC, Kodi, TiviMate and anything else that reads
extended M3U. Curated by [Flint Technology](https://github.com/AsyraniAzni).

**Every channel in this repo was probed end-to-end before being published** — the verifier
fetches the manifest, follows one level of HLS master → variant, and requests the first
media segment. A playlist entry that does not return real media is not written here.
Entries needing DRM are excluded, because they cannot play in a third-party player.

Verified: **2026-12-07** — 599 live channels out of 2,257 probed.

## Quick start

| What | URL |
|---|---|
| Malaysia | `https://raw.githubusercontent.com/AsyraniAzni/iptv-playlists/main/countries/my/all.m3u` |
| All countries | `.../countries/all-countries.m3u` |
| News (worldwide) | `.../genres/news.m3u` |
| Everything | `.../all.m3u` |

Paste one of those URLs into Fermata as a **URL file source**. In VLC: *Media → Open Network Stream*.

## Layout

```
countries/<code>/all.m3u     everything verified for that country
countries/<code>/<genre>.m3u that country, split by genre
countries/all-countries.m3u  every country combined
genres/<genre>.m3u           that genre, worldwide
genres/all-genres.m3u        every genre combined
all.m3u                      everything in this repo
```

Countries: `my` Malaysia, `sg` Singapore, `id` Indonesia, `th` Thailand, `bn` Brunei,
`vn` Vietnam, `ph` Philippines.

Genres: `news`, `movies`, `sports`, `kids`, `documentary`, `music`.

## Adding, editing, removing a channel

All changes go through `scripts/build.py`, not by hand — that is what keeps the
"verified" claim true.

```bash
# add or edit a channel
python3 scripts/build.py add --country my --name "TV3" --url "https://example/tv3.m3u8" --genre general

# remove a channel by URL
python3 scripts/build.py remove --url "https://example/tv3.m3u8"

# re-verify everything and rewrite the playlists
python3 scripts/build.py verify
```

`add` verifies the stream before recording it and refuses to store a dead URL.
`verify` re-probes every stored channel and drops the ones that stopped working,
so the repo does not rot silently.

Channels live in `data/channels.json` — the single source of truth. The `.m3u` files
are generated from it and should not be edited directly.

## A note on the `#EXTVLCOPT` lines

Some streams return **403 without a `Referer`**. Those entries carry

```
#EXTVLCOPT:http-referrer=https://...
```

VLC and Fermata honour it. If you strip those lines, the channel will stop working.
This is measured, not theoretical: RTM's channels return 403 without the referrer.

## Legal

These playlists point at streams that are **publicly accessible on the internet**. This
repository hosts no video and re-encodes nothing — it is a directory of URLs, most
originating from [iptv-org](https://github.com/iptv-org/iptv), plus Malaysia's public
broadcaster RTM.

Whether a given stream is licensed in your country is **your responsibility**. Many
publicly-listed streams are unauthorised redistributions. Use your own judgement, and
prefer official sources. Nothing here is a licence to redistribute anything.

## Credits

Aggregation derived from [iptv-org](https://github.com/iptv-org/iptv) (CC0 for the
list data). Channel names and logos belong to their owners.

## Maintenance

Run `python3 scripts/build.py verify` before each commit, or wire the included
GitHub Actions workflow so it runs on a schedule and opens a PR when channels die.
