# Show Greetings for Home Assistant

A Home Assistant app that lets visitors to your Christmas light show book a personal greeting,
like "Breaking news: Johnny ate Santa's cookies!", that scrolls on a pixel overlay model in your
[Falcon Player (FPP)](https://github.com/FalconChristmas/fpp) show at the time they pick.

- Phone-friendly booking page with a live LED preview, message styles for all ages, and an optional gift line
- Approvals, a word filter that checks names and gift ideas, and per-visitor rate limits
- Admin page in the Home Assistant sidebar, with a yard-sign QR code
- Alerts to a Home Assistant webhook with Approve/Deny links
- The booking page stays up when FPP is powered off; messages go to FPP over the network when it's on
- One-time import from the Show Greetings FPP plugin

## Install

[![Add repository](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2Fcurfew3749%2Fha-show-greetings)

Or: **Settings → Apps → App store → ⋮ → Repositories**, add
`https://github.com/curfew3749/ha-show-greetings`, then install **Show Greetings**.

Setup, publishing the booking page safely, and alerts are covered in
[the documentation](show_greetings/DOCS.md).

## Requirements

- Home Assistant OS or Supervised (apps aren't available on Container or Core installs)
- FPP 9 or later with a pixel overlay model to draw on, reachable from Home Assistant

## License

GPL v2. See [LICENSE](LICENSE).
